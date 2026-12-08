/*
 * wallora-x11-helper - turn a renderer window into a click-through desktop window.
 *
 * Wallpaper Engine renderer (linux-wallpaperengine) creates a normal GLFW
 * window under XWayland when it cannot use wlr-layer-shell directly (GNOME),
 * or when the desktop compositor should keep its own desktop icons above the
 * wallpaper (KDE Plasma).
 *
 * This helper finds that window by the renderer's PID, moves it to the target
 * monitor, marks it as a desktop window below all normal windows, makes it
 * sticky on every virtual desktop and installs an empty XFixes input shape so
 * clicks, drags and scrolls pass through to the desktop.
 *
 * It is deliberately dependency-light: libX11, libXext and libXfixes, all of
 * which are already present in a Fedora desktop installation.
 *
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

#define _GNU_SOURCE
#include <X11/Xatom.h>
#include <X11/Xlib.h>
#include <X11/Xutil.h>
#include <X11/extensions/Xfixes.h>
#include <X11/extensions/shape.h>

#include <errno.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/types.h>
#include <time.h>
#include <unistd.h>

static volatile sig_atomic_t g_stop = 0;

static void on_signal (int signum) {
    (void) signum;
    g_stop = 1;
}

static void sleep_ms (long milliseconds) {
    struct timespec ts;
    ts.tv_sec = milliseconds / 1000;
    ts.tv_nsec = (milliseconds % 1000) * 1000000L;
    nanosleep (&ts, NULL);
}

static int x_error_handler (Display* display, XErrorEvent* event) {
    (void) display;
    (void) event;
    /* Windows disappear while we iterate them; that is expected. */
    return 0;
}

static int get_cardinal_property (Display* display, Window window, Atom property, unsigned long* value) {
    Atom actual_type = None;
    int actual_format = 0;
    unsigned long count = 0;
    unsigned long remaining = 0;
    unsigned char* data = NULL;

    int status = XGetWindowProperty (
	display, window, property, 0, 1, False, XA_CARDINAL, &actual_type, &actual_format, &count, &remaining, &data
    );
    if (status != Success || data == NULL || actual_format != 32 || count < 1) {
	if (data != NULL) {
	    XFree (data);
	}
	return 0;
    }
    *value = *((unsigned long*) data);
    XFree (data);
    return 1;
}

static int get_atom_list_contains (Display* display, Window window, Atom property, Atom needle) {
    Atom actual_type = None;
    int actual_format = 0;
    unsigned long count = 0;
    unsigned long remaining = 0;
    unsigned char* data = NULL;
    int found = 0;

    int status = XGetWindowProperty (
	display, window, property, 0, 32, False, XA_ATOM, &actual_type, &actual_format, &count, &remaining, &data
    );
    if (status == Success && data != NULL && actual_format == 32) {
	Atom* atoms = (Atom*) data;
	for (unsigned long i = 0; i < count; i++) {
	    if (atoms[i] == needle) {
		found = 1;
		break;
	    }
	}
    }
    if (data != NULL) {
	XFree (data);
    }
    return found;
}

static int window_is_viewable (Display* display, Window window) {
    XWindowAttributes attributes;
    if (!XGetWindowAttributes (display, window, &attributes)) {
	return 0;
    }
    return attributes.map_state == IsViewable;
}

static Window find_window_for_pid (Display* display, Window root, pid_t pid, int depth) {
    Window parent = None;
    Window* children = NULL;
    unsigned int child_count = 0;

    if (depth > 8) {
	return None;
    }
    if (!XQueryTree (display, root, &root, &parent, &children, &child_count)) {
	return None;
    }
    Window result = None;
    for (unsigned int i = 0; i < child_count && result == None; i++) {
	unsigned long window_pid = 0;
	if (get_cardinal_property (display, children[i], XInternAtom (display, "_NET_WM_PID", False), &window_pid)
	    && window_pid == (unsigned long) pid) {
	    result = children[i];
	    break;
	}
	/* GLFW descendants can be reparented by the WM; recurse too. */
	result = find_window_for_pid (display, children[i], pid, depth + 1);
    }
    if (children != NULL) {
	XFree (children);
    }
    return result;
}

static Window find_window_by_class (Display* display, Window root) {
    Window parent = None;
    Window* children = NULL;
    unsigned int child_count = 0;
    Window result = None;

    if (!XQueryTree (display, root, &root, &parent, &children, &child_count)) {
	return None;
    }
    for (unsigned int i = 0; i < child_count && result == None; i++) {
	XClassHint hint;
	memset (&hint, 0, sizeof (hint));
	if (XGetClassHint (display, children[i], &hint)) {
	    if ((hint.res_name && strstr (hint.res_name, "wallpaperengine")) ||
		(hint.res_class && strstr (hint.res_class, "Wallpaperengine")) ||
		(hint.res_class && strstr (hint.res_class, "wallpaperengine"))) {
		result = children[i];
	    }
	    if (hint.res_name) {
		XFree (hint.res_name);
	    }
	    if (hint.res_class) {
		XFree (hint.res_class);
	    }
	}
	if (result == None) {
	    result = find_window_by_class (display, children[i]);
	}
    }
    if (children != NULL) {
	XFree (children);
    }
    return result;
}

static void set_cardinal (Display* display, Window window, const char* name, unsigned long value) {
    Atom atom = XInternAtom (display, name, False);
    XChangeProperty (display, window, atom, XA_CARDINAL, 32, PropModeReplace, (unsigned char*) &value, 1);
}

static void set_atom_array (Display* display, Window window, const char* name, Atom* values, int count) {
    Atom atom = XInternAtom (display, name, False);
    XChangeProperty (display, window, atom, XA_ATOM, 32, PropModeReplace, (unsigned char*) values, count);
}

static void apply_desktop_hints (Display* display, Window window, int input_none) {
    Atom desktop = XInternAtom (display, "_NET_WM_WINDOW_TYPE_DESKTOP", False);
    Atom type_atom = XInternAtom (display, "_NET_WM_WINDOW_TYPE", False);
    Atom below = XInternAtom (display, "_NET_WM_STATE_BELOW", False);
    Atom sticky = XInternAtom (display, "_NET_WM_STATE_STICKY", False);
    Atom skip_taskbar = XInternAtom (display, "_NET_WM_STATE_SKIP_TASKBAR", False);
    Atom skip_pager = XInternAtom (display, "_NET_WM_STATE_SKIP_PAGER", False);
    Atom states[4] = { below, sticky, skip_taskbar, skip_pager };

    XChangeProperty (display, window, type_atom, XA_ATOM, 32, PropModeReplace, (unsigned char*) &desktop, 1);
    set_atom_array (display, window, "_NET_WM_STATE", states, 4);
    set_cardinal (display, window, "_NET_WM_DESKTOP", 0xFFFFFFFFUL);

    /* Desktop windows should never be focusable by the task switcher. */
    XWMHints* hints = XGetWMHints (display, window);
    if (hints != NULL) {
	hints->flags |= InputHint;
	hints->input = False;
	XSetWMHints (display, window, hints);
	XFree (hints);
    }

    if (input_none) {
	int shape_event_base = 0;
	int shape_error_base = 0;
	if (XShapeQueryExtension (display, &shape_event_base, &shape_error_base)) {
	    XShapeCombineRectangles (display, window, ShapeInput, 0, 0, NULL, 0, ShapeSet, Unsorted);
	}
	int fixes_event_base = 0;
	int fixes_error_base = 0;
	if (XFixesQueryExtension (display, &fixes_event_base, &fixes_error_base)) {
	    XserverRegion region = XFixesCreateRegion (display, NULL, 0);
	    XFixesSetWindowShapeRegion (display, window, ShapeInput, 0, 0, region);
	    XFixesDestroyRegion (display, region);
	}
    }

    XLowerWindow (display, window);
    XFlush (display);
}

static void set_window_title (Display* display, Window window, const char* title) {
    XStoreName (display, window, title);
    Atom utf8 = XInternAtom (display, "UTF8_STRING", False);
    Atom net_name = XInternAtom (display, "_NET_WM_NAME", False);
    XChangeProperty (
	display, window, net_name, utf8, 8, PropModeReplace, (unsigned char*) title, (int) strlen (title)
    );
}

static void usage (const char* program) {
    fprintf (
	stderr,
	"Usage: %s --pid PID [options]\n"
	"\n"
	"Options:\n"
	"  --pid PID             renderer process id to attach to\n"
	"  --geometry X,Y,W,H    move and resize the window (global X11 coordinates)\n"
	"  --desktop             mark the window as a desktop window (default)\n"
	"  --no-desktop          only move the window, do not change its type\n"
	"  --input-none          install an empty input shape (click-through)\n"
	"  --no-input-none       keep the window interactive\n"
	"  --title TITLE         window title used for diagnostics\n"
	"  --timeout SECONDS     how long to wait for the window to appear (default 20)\n"
	"  --retry-ms MS         polling interval while waiting (default 250)\n"
	"  --once                apply the hints once and exit\n"
	"  --quiet               do not print status messages\n"
	"  --help                show this help\n",
	program
    );
}

int main (int argc, char** argv) {
    pid_t pid = 0;
    int geometry_set = 0;
    int geometry_x = 0;
    int geometry_y = 0;
    int geometry_w = 0;
    int geometry_h = 0;
    int desktop = 1;
    int input_none = 1;
    int timeout_seconds = 20;
    int retry_ms = 250;
    int once = 0;
    int quiet = 0;
    const char* title = "wallora desktop";

    for (int i = 1; i < argc; i++) {
	if (strcmp (argv[i], "--pid") == 0 && i + 1 < argc) {
	    pid = (pid_t) strtol (argv[++i], NULL, 10);
	} else if (strcmp (argv[i], "--geometry") == 0 && i + 1 < argc) {
	    if (sscanf (argv[++i], "%d,%d,%d,%d", &geometry_x, &geometry_y, &geometry_w, &geometry_h) != 4) {
		fprintf (stderr, "Invalid --geometry, expected X,Y,W,H\n");
		return 2;
	    }
	    geometry_set = 1;
	} else if (strcmp (argv[i], "--desktop") == 0) {
	    desktop = 1;
	} else if (strcmp (argv[i], "--no-desktop") == 0) {
	    desktop = 0;
	} else if (strcmp (argv[i], "--input-none") == 0) {
	    input_none = 1;
	} else if (strcmp (argv[i], "--no-input-none") == 0) {
	    input_none = 0;
	} else if (strcmp (argv[i], "--title") == 0 && i + 1 < argc) {
	    title = argv[++i];
	} else if (strcmp (argv[i], "--timeout") == 0 && i + 1 < argc) {
	    timeout_seconds = (int) strtol (argv[++i], NULL, 10);
	} else if (strcmp (argv[i], "--retry-ms") == 0 && i + 1 < argc) {
	    retry_ms = (int) strtol (argv[++i], NULL, 10);
	} else if (strcmp (argv[i], "--once") == 0) {
	    once = 1;
	} else if (strcmp (argv[i], "--quiet") == 0) {
	    quiet = 1;
	} else if (strcmp (argv[i], "--help") == 0 || strcmp (argv[i], "-h") == 0) {
	    usage (argv[0]);
	    return 0;
	} else {
	    fprintf (stderr, "Unknown option: %s\n", argv[i]);
	    usage (argv[0]);
	    return 2;
	}
    }

    if (pid <= 0) {
	fprintf (stderr, "--pid is required\n");
	return 2;
    }
    if (timeout_seconds < 1) {
	timeout_seconds = 1;
    }
    if (retry_ms < 50) {
	retry_ms = 50;
    }

    signal (SIGTERM, on_signal);
    signal (SIGINT, on_signal);
    signal (SIGHUP, on_signal);

    Display* display = XOpenDisplay (NULL);
    if (display == NULL) {
	fprintf (stderr, "Cannot open X display %s\n", XDisplayName (NULL));
	return 1;
    }
    XSetErrorHandler (x_error_handler);

    Window root = DefaultRootWindow (display);
    Window window = None;
    long waited_ms = 0;
    long timeout_ms = (long) timeout_seconds * 1000L;

    while (!g_stop && waited_ms <= timeout_ms) {
	window = find_window_for_pid (display, root, pid, 0);
	if (window == None) {
	    window = find_window_by_class (display, root);
	}
	if (window != None && window_is_viewable (display, window)) {
	    break;
	}
	window = None;
	sleep_ms (retry_ms);
	waited_ms += retry_ms;
    }

    if (window == None) {
	fprintf (stderr, "Renderer window for pid %ld did not appear within %d seconds\n", (long) pid, timeout_seconds);
	XCloseDisplay (display);
	return 1;
    }

    if (!quiet) {
	fprintf (stdout, "Attached to window 0x%lx for pid %ld\n", (unsigned long) window, (long) pid);
	fflush (stdout);
    }

    if (geometry_set) {
	XMoveResizeWindow (display, window, geometry_x, geometry_y, (unsigned) geometry_w, (unsigned) geometry_h);
	XFlush (display);
    }
    set_window_title (display, window, title);
    if (desktop) {
	apply_desktop_hints (display, window, input_none);
    }

    if (once) {
	XSync (display, False);
	XCloseDisplay (display);
	return 0;
    }

    /* Keep the hints and geometry enforced.  Compositors may re-stack or
     * resize XWayland windows after monitor changes; this loop is cheap and
     * makes the setup self-healing. */
    int ticks = 0;
    while (!g_stop) {
	sleep_ms (1000);
	ticks++;

	if (kill (pid, 0) != 0 && errno == ESRCH) {
	    break;
	}

	Window current = find_window_for_pid (display, root, pid, 0);
	if (current == None) {
	    current = window;
	    XWindowAttributes attributes;
	    if (!XGetWindowAttributes (display, current, &attributes) || attributes.map_state != IsViewable) {
		/* The renderer may recreate its window; look again. */
		current = find_window_by_class (display, root);
		if (current == None) {
		    continue;
		}
	    }
	}
	window = current;

	if (geometry_set) {
	    XWindowAttributes attributes;
	    if (XGetWindowAttributes (display, window, &attributes)) {
		if (attributes.x != geometry_x || attributes.y != geometry_y ||
		    attributes.width != geometry_w || attributes.height != geometry_h) {
		    XMoveResizeWindow (
			display, window, geometry_x, geometry_y, (unsigned) geometry_w, (unsigned) geometry_h
		    );
		}
	    }
	}

	/* Re-apply the type/state periodically; cheap and fixes compositor
	 * stacking races after desktop switches. */
	if (desktop && ticks % 5 == 0) {
	    Atom type_atom = XInternAtom (display, "_NET_WM_WINDOW_TYPE", False);
	    Atom desktop_atom = XInternAtom (display, "_NET_WM_WINDOW_TYPE_DESKTOP", False);
	    if (!get_atom_list_contains (display, window, type_atom, desktop_atom)) {
		apply_desktop_hints (display, window, input_none);
	    }
	}
	XFlush (display);
    }

    XCloseDisplay (display);
    return 0;
}
