#include "FBOProvider.h"
#include <algorithm>
#include <cmath>
#include <gmpxx.h>

using namespace WallpaperEngine::Render;
using namespace WallpaperEngine::Data::Model;

FBOProvider::FBOProvider (const FBOProvider* parent) : m_parent (parent) { }

namespace {
uint32_t scaledDimension (const float value) {
    const float factor = renderScaleFactor ();
    if (factor == 1.0f) {
	return static_cast<uint32_t> (value);
    }
    return std::max (1u, static_cast<uint32_t> (std::lround (value * factor)));
}
}

std::shared_ptr<CFBO> FBOProvider::create (const FBO& base, uint32_t flags, const glm::vec2 size) {
    return this->m_fbos[base.name] = std::make_shared<CFBO> (
	       base.name,
	       // TODO: PROPERLY DETERMINE FBO FORMAT BASED ON THE STRING
	       TextureFormat_ARGB8888, flags, base.scale, scaledDimension (size.x / base.scale),
	       scaledDimension (size.y / base.scale), scaledDimension (size.x / base.scale),
	       scaledDimension (size.y / base.scale)
	   );
}

std::shared_ptr<CFBO> FBOProvider::create (
    const std::string& name, TextureFormat format, uint32_t flags, float scale, glm::vec2 realSize,
    glm::vec2 textureSize
) {
    return this->m_fbos[name] = std::make_shared<CFBO> (
	       name, TextureFormat_ARGB8888, flags, scale, scaledDimension (realSize.x), scaledDimension (realSize.y),
	       scaledDimension (textureSize.x), scaledDimension (textureSize.y)
	   );
}

std::shared_ptr<CFBO> FBOProvider::alias (const std::string& newName, const std::string& original) {
    return this->m_fbos[newName] = this->m_fbos[original];
}

std::shared_ptr<CFBO> FBOProvider::find (const std::string& name) const {
    if (const auto it = this->m_fbos.find (name); it != this->m_fbos.end ()) {
	return it->second;
    }

    if (this->m_parent == nullptr) {
	return nullptr;
    }

    return this->m_parent->find (name);
}