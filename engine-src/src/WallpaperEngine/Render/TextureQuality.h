#pragma once

namespace WallpaperEngine::Render {
/** How texture filtering is set up. Default keeps the engine's original behaviour. */
enum class TextureFilterMode { Default, Linear, Nearest };

/**
 * Number of largest mipmap levels that are not uploaded to the GPU (--texture-quality).
 * 0 keeps every level, 1 halves texture resolution, 2 quarters it.
 */
inline int& textureSkipMips () {
    static int skip = 0;
    return skip;
}

/** Texture filter override (--texture-filter). */
inline TextureFilterMode& textureFilterMode () {
    static TextureFilterMode mode = TextureFilterMode::Default;
    return mode;
}
}
