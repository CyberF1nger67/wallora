# Build the small X11 helper used by the GNOME backend and the KDE
# desktop-window fallback.
#
#   make            build ./wallora-x11-helper
#   make install    install to ~/.local/bin
#   make clean

CC ?= cc
CFLAGS ?= -O2 -g -Wall -Wextra
PKG_CONFIG ?= pkg-config

X11_CFLAGS := $(shell $(PKG_CONFIG) --cflags x11 xext xfixes 2>/dev/null)
X11_LIBS := $(shell $(PKG_CONFIG) --libs x11 xext xfixes 2>/dev/null)

ifeq ($(strip $(X11_LIBS)),)
X11_CFLAGS :=
X11_LIBS := -lX11 -lXext -lXfixes
endif

PREFIX ?= $(HOME)/.local

.PHONY: all install clean

all: wallora-x11-helper

wallora-x11-helper: wallora-x11-helper.c
	$(CC) $(CFLAGS) $(X11_CFLAGS) -o $@ $< $(X11_LIBS)

install: wallora-x11-helper
	install -Dm755 wallora-x11-helper "$(DESTDIR)$(PREFIX)/bin/wallora-x11-helper"

clean:
	rm -f wallora-x11-helper
