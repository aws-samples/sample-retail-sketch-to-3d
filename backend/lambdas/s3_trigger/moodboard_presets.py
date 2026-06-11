"""
Static moodboard preset data for variant generation.

Each moodboard defines 5 variant presets with color, material, pattern,
and mood prompt combinations that represent a curated fashion trend.
"""

MOODBOARD_PRESETS = {
    "quiet-luxury": [
        {"color": "camel", "material": "cashmere", "pattern": "None (solid)", "moodPrompt": "quiet luxury minimalist elegance"},
        {"color": "ivory", "material": "silk", "pattern": "None (solid)", "moodPrompt": "quiet luxury minimalist elegance"},
        {"color": "charcoal", "material": "wool", "pattern": "None (solid)", "moodPrompt": "quiet luxury minimalist elegance"},
        {"color": "camel", "material": "wool", "pattern": "None (solid)", "moodPrompt": "quiet luxury minimalist elegance"},
        {"color": "ivory", "material": "cashmere", "pattern": "None (solid)", "moodPrompt": "quiet luxury minimalist elegance"},
    ],
    "bold-color-block": [
        {"color": "royal blue", "material": "cotton", "pattern": "None (solid)", "moodPrompt": "bold color block high contrast fashion"},
        {"color": "red", "material": "silk", "pattern": "None (solid)", "moodPrompt": "bold color block high contrast fashion"},
        {"color": "yellow", "material": "cotton", "pattern": "None (solid)", "moodPrompt": "bold color block high contrast fashion"},
        {"color": "royal blue", "material": "silk", "pattern": "None (solid)", "moodPrompt": "bold color block high contrast fashion"},
        {"color": "red", "material": "cotton", "pattern": "None (solid)", "moodPrompt": "bold color block high contrast fashion"},
    ],
    "dark-romance": [
        {"color": "black", "material": "velvet", "pattern": "Lace", "moodPrompt": "dark romance gothic elegance moody"},
        {"color": "burgundy", "material": "silk", "pattern": "Lace", "moodPrompt": "dark romance gothic elegance moody"},
        {"color": "plum", "material": "velvet", "pattern": "Lace", "moodPrompt": "dark romance gothic elegance moody"},
        {"color": "black", "material": "silk", "pattern": "Lace", "moodPrompt": "dark romance gothic elegance moody"},
        {"color": "burgundy", "material": "velvet", "pattern": "Lace", "moodPrompt": "dark romance gothic elegance moody"},
    ],
    "coastal-summer": [
        {"color": "white", "material": "linen", "pattern": "Thin stripes", "moodPrompt": "coastal summer breezy relaxed seaside"},
        {"color": "sky blue", "material": "cotton", "pattern": "Thin stripes", "moodPrompt": "coastal summer breezy relaxed seaside"},
        {"color": "tan", "material": "linen", "pattern": "Thin stripes", "moodPrompt": "coastal summer breezy relaxed seaside"},
        {"color": "white", "material": "cotton", "pattern": "Thin stripes", "moodPrompt": "coastal summer breezy relaxed seaside"},
        {"color": "sky blue", "material": "linen", "pattern": "Thin stripes", "moodPrompt": "coastal summer breezy relaxed seaside"},
    ],
    "english-garden": [
        {"color": "ivory", "material": "cotton", "pattern": "Floral", "moodPrompt": "english garden romantic botanical floral"},
        {"color": "sage", "material": "linen", "pattern": "Floral", "moodPrompt": "english garden romantic botanical floral"},
        {"color": "blush", "material": "silk", "pattern": "Floral", "moodPrompt": "english garden romantic botanical floral"},
        {"color": "ivory", "material": "linen", "pattern": "Floral", "moodPrompt": "english garden romantic botanical floral"},
        {"color": "sage", "material": "cotton", "pattern": "Floral", "moodPrompt": "english garden romantic botanical floral"},
    ],
    "urban-edge": [
        {"color": "black", "material": "leather", "pattern": "Geometric", "moodPrompt": "urban edge streetwear industrial modern"},
        {"color": "charcoal", "material": "denim", "pattern": "Geometric", "moodPrompt": "urban edge streetwear industrial modern"},
        {"color": "white", "material": "leather", "pattern": "Geometric", "moodPrompt": "urban edge streetwear industrial modern"},
        {"color": "black", "material": "denim", "pattern": "Geometric", "moodPrompt": "urban edge streetwear industrial modern"},
        {"color": "charcoal", "material": "leather", "pattern": "Geometric", "moodPrompt": "urban edge streetwear industrial modern"},
    ],
    "retro-pop": [
        {"color": "orange", "material": "corduroy", "pattern": "Geometric", "moodPrompt": "retro pop vintage 1970s groovy"},
        {"color": "mustard", "material": "suede", "pattern": "Geometric", "moodPrompt": "retro pop vintage 1970s groovy"},
        {"color": "brown", "material": "corduroy", "pattern": "Geometric", "moodPrompt": "retro pop vintage 1970s groovy"},
        {"color": "orange", "material": "suede", "pattern": "Geometric", "moodPrompt": "retro pop vintage 1970s groovy"},
        {"color": "mustard", "material": "corduroy", "pattern": "Geometric", "moodPrompt": "retro pop vintage 1970s groovy"},
    ],
    "tropical-escape": [
        {"color": "emerald", "material": "silk", "pattern": "Tropical floral", "moodPrompt": "tropical escape lush paradise vibrant"},
        {"color": "coral", "material": "linen", "pattern": "Tropical floral", "moodPrompt": "tropical escape lush paradise vibrant"},
        {"color": "white", "material": "silk", "pattern": "Tropical floral", "moodPrompt": "tropical escape lush paradise vibrant"},
        {"color": "emerald", "material": "linen", "pattern": "Tropical floral", "moodPrompt": "tropical escape lush paradise vibrant"},
        {"color": "coral", "material": "silk", "pattern": "Tropical floral", "moodPrompt": "tropical escape lush paradise vibrant"},
    ],
}

VALID_MOODBOARD_IDS = set(MOODBOARD_PRESETS.keys())
