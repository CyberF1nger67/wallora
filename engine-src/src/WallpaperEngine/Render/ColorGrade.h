#pragma once

namespace WallpaperEngine::Render {
/** Color scheme applied to the finished wallpaper frame (--color-scheme). */
enum class ColorScheme { Default, Grayscale, Sepia, Invert };

/**
 * Color adjustments applied to the finished frame. Sliders are -100..100 and 0 is neutral.
 * Neutral values leave the frame exactly as the wallpaper drew it.
 */
struct ColorGrade {
    ColorScheme scheme = ColorScheme::Default;
    int temperature = 0; /* --color-temperature: negative cools, positive warms */
    int brightness = 0;  /* --brightness */
    int contrast = 0;    /* --contrast */
    int saturation = 0;  /* --saturation */
};

/** Process-wide color grade, set once from the command line (like renderScaleFactor). */
inline ColorGrade& colorGrade () {
    static ColorGrade grade;
    return grade;
}
}
