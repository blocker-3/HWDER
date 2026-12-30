#include "host/language.h"

#include <utility>

#include <SDL3/SDL.h>

namespace host {
// Windows: the display languages; Linux: LANG and LANGUAGE. SDL_PREFERRED_LOCALES=zh_TW,en overrides both (SDL hint).
std::vector<std::string> preferred_languages() {
    std::vector<std::string> out;
    int count = 0;
    SDL_Locale** locales = SDL_GetPreferredLocales(&count);
    if (!locales) return out;
    for (int i = 0; i < count && locales[i]; i++) {
        if (!locales[i]->language) continue;
        std::string name = locales[i]->language;
        if (locales[i]->country) name += std::string("_") + locales[i]->country;
        out.push_back(std::move(name));
    }
    SDL_free(locales);
    return out;
}
}  // namespace host
