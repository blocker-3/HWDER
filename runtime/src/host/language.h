// The language the game is asked to start in (am GetDesiredLanguage), from the user's OS settings.
#pragma once
#include <string>
#include <vector>

namespace host {
// The user's languages, best first, as "ko_KR" or "ko" (host/language.cpp).
std::vector<std::string> preferred_languages();

// The Japanese release (title 01002AB007FD2000) is the one for Asia: its control data lists Japanese, Korean,
// Traditional and Simplified Chinese, and its language setup knows exactly these four codes (anything else
// becomes Japanese). The first of them among the user's languages, else Japanese.
inline const char* asia_release_language(const std::vector<std::string>& preferred) {
    for (const std::string& locale : preferred) {
        const std::string language = locale.substr(0, locale.find_first_of("_-"));
        if (language == "ja") return "ja";
        if (language == "ko") return "ko";
        if (language != "zh") continue;
        for (const char* traditional : {"Hant", "TW", "HK", "MO"})
            if (locale.find(traditional) != std::string::npos) return "zh-Hant";
        return "zh-Hans";
    }
    return "ja";
}
}  // namespace host
