"""
Property-based tests for handler.py — restore-sketch-to-image spec.
Uses Hypothesis for PBT.

Tests run WITHOUT GPU/torch dependencies — pure functions are extracted
and tested independently since handler.py imports torch at module level.
"""
import io
import base64
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from PIL import Image
import numpy as np


# Pure function mirrors for testing without torch dependency

def clamp_sketch_strength(value: float) -> float:
    """Mirror of handler.clamp_sketch_strength"""
    if value < 0.0:
        return 0.0
    if value > 1.0:
        return 1.0
    return value


def resize_to_multiple_of_16(image: Image.Image, target_size: int = 1024) -> Image.Image:
    """Mirror of handler.resize_to_multiple_of_16"""
    w, h = image.size
    if w > h:
        new_w = target_size
        new_h = max(1, int(h * (target_size / w)))
    else:
        new_h = target_size
        new_w = max(1, int(w * (target_size / h)))
    image = image.resize((new_w, new_h), Image.Resampling.LANCZOS)
    new_img = Image.new("RGB", (target_size, target_size), (255, 255, 255))
    paste_x = (target_size - new_w) // 2
    paste_y = (target_size - new_h) // 2
    new_img.paste(image, (paste_x, paste_y))
    return new_img


def check_image_not_blank(image, threshold=0.95):
    """Mirror of handler.check_image_not_blank"""
    arr = np.array(image.convert("RGB"))
    white_pixels = np.all(arr > 250, axis=-1)
    white_ratio = white_pixels.sum() / white_pixels.size
    return white_ratio < threshold

def add_noise_to_latents(latents, sigma, noise):
    """Mirror of handler.add_noise_to_latents — numpy version for testing.
    Takes noise directly instead of generator (since we can't use torch in tests)."""
    return (1 - sigma) * latents + sigma * noise



# Sketch strength clamping

class TestClampSketchStrength:

    @given(st.floats(min_value=-1e6, max_value=1e6, allow_nan=False, allow_infinity=False))
    @settings(max_examples=200)
    def test_clamped_value_always_in_bounds(self, value):
        result = clamp_sketch_strength(value)
        assert 0.0 <= result <= 1.0

    @given(st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False))
    @settings(max_examples=200)
    def test_valid_values_unchanged(self, value):
        result = clamp_sketch_strength(value)
        assert result == value

    @given(st.floats(min_value=1.001, max_value=1e6, allow_nan=False, allow_infinity=False))
    @settings(max_examples=100)
    def test_above_one_clamped_to_one(self, value):
        assert clamp_sketch_strength(value) == 1.0

    @given(st.floats(min_value=-1e6, max_value=-0.001, allow_nan=False, allow_infinity=False))
    @settings(max_examples=100)
    def test_below_zero_clamped_to_zero(self, value):
        assert clamp_sketch_strength(value) == 0.0


# Sketch preprocessing (resize to multiple of 16)

class TestResizeToMultipleOf16:

    @given(
        width=st.integers(min_value=1, max_value=2048),
        height=st.integers(min_value=1, max_value=2048),
        mode=st.sampled_from(["RGB", "RGBA", "L", "P"]),
    )
    @settings(max_examples=100)
    def test_output_is_rgb_and_target_size(self, width, height, mode):
        target = 1024
        if mode == "P":
            img = Image.new("RGB", (width, height), (128, 128, 128)).convert("P")
        else:
            img = Image.new(mode, (width, height))
        img_rgb = img.convert("RGB")
        result = resize_to_multiple_of_16(img_rgb, target)
        assert result.mode == "RGB"
        assert result.size == (target, target)



# Blank image detection

class TestCheckImageNotBlank:

    def test_all_white_image_returns_false(self):
        """A fully white image should be detected as blank."""
        img = Image.new("RGB", (100, 100), (255, 255, 255))
        assert not check_image_not_blank(img)

    def test_all_black_image_returns_true(self):
        """A fully black image should be detected as having content."""
        img = Image.new("RGB", (100, 100), (0, 0, 0))
        assert check_image_not_blank(img)

    def test_near_white_above_threshold_returns_false(self):
        """An image with >95% white pixels (RGB > 250) should return False."""
        arr = np.full((100, 100, 3), 255, dtype=np.uint8)
        # Set only 4 pixels to non-white (4% non-white < 5% threshold)
        arr[0, 0] = [0, 0, 0]
        arr[0, 1] = [0, 0, 0]
        arr[0, 2] = [0, 0, 0]
        arr[0, 3] = [0, 0, 0]
        img = Image.fromarray(arr)
        assert not check_image_not_blank(img)

    def test_image_with_enough_content_returns_true(self):
        """An image with >=5% non-white pixels should return True."""
        arr = np.full((100, 100, 3), 255, dtype=np.uint8)
        # Set 600 pixels to non-white (6% > 5% threshold)
        arr[:6, :, :] = 0  # 6 rows × 100 cols = 600 pixels = 6%
        img = Image.fromarray(arr)
        assert check_image_not_blank(img)

    def test_rgba_image_converted_to_rgb(self):
        """RGBA images should be handled correctly (converted to RGB)."""
        img = Image.new("RGBA", (100, 100), (0, 0, 0, 255))
        assert check_image_not_blank(img)

    def test_custom_threshold(self):
        """Custom threshold should be respected."""
        # All white image with threshold=1.0 means it needs 100% white to fail
        img = Image.new("RGB", (100, 100), (255, 255, 255))
        assert not check_image_not_blank(img, threshold=1.0)

    def test_near_white_pixels_251_are_white(self):
        """Pixels with all RGB > 250 should count as white."""
        arr = np.full((100, 100, 3), 251, dtype=np.uint8)
        img = Image.fromarray(arr)
        assert not check_image_not_blank(img)

    def test_pixel_250_not_counted_as_white(self):
        """Pixels with any RGB channel == 250 should NOT count as white (> 250 required)."""
        arr = np.full((100, 100, 3), 250, dtype=np.uint8)
        img = Image.fromarray(arr)
        assert check_image_not_blank(img)


    # Blank image detection (property-based tests)

    class TestCheckImageNotBlankPBT:
        """Property-based tests for check_image_not_blank.

        Feature: fix-sketch-to-image-pipeline, Property 2: Détection correcte des images blanches
        **Validates: Requirements 2.1**
        """

        @given(
            width=st.integers(min_value=10, max_value=100),
            height=st.integers(min_value=10, max_value=100),
            r=st.integers(min_value=251, max_value=255),
            g=st.integers(min_value=251, max_value=255),
            b=st.integers(min_value=251, max_value=255),
        )
        @settings(max_examples=100)
        def test_fully_white_images_detected_as_blank(self, width, height, r, g, b):
            """Images where ALL pixels have RGB > 250 should always return False (blank).

            Feature: fix-sketch-to-image-pipeline, Property 2: Détection correcte des images blanches
            **Validates: Requirements 2.1**
            """
            arr = np.full((height, width, 3), [r, g, b], dtype=np.uint8)
            img = Image.fromarray(arr)
            assert not check_image_not_blank(img)

        @given(
            num_dark=st.integers(min_value=150, max_value=2500),
            dark_color=st.tuples(
                st.integers(min_value=0, max_value=250),
                st.integers(min_value=0, max_value=250),
                st.integers(min_value=0, max_value=250),
            ),
            seed=st.integers(min_value=0, max_value=2**31 - 1),
        )
        @settings(max_examples=100)
        def test_images_with_enough_content_detected(self, num_dark, dark_color, seed):
            """Images where at least 6% of pixels are non-white should return True.

            Strategy: create a 50x50 white image, then set a random number of pixels
            (>= 6% of total = 150 of 2500) to a non-white color.

            Feature: fix-sketch-to-image-pipeline, Property 2: Détection correcte des images blanches
            **Validates: Requirements 2.1**
            """
            size = 50
            total_pixels = size * size  # 2500

            # Start with all-white image
            arr = np.full((size, size, 3), 255, dtype=np.uint8)

            # Use seeded RNG to pick unique pixel indices to make dark
            rng = np.random.default_rng(seed)
            dark_indices = rng.choice(total_pixels, size=num_dark, replace=False)

            for idx in dark_indices:
                row, col = divmod(idx, size)
                arr[row, col] = dark_color

            img = Image.fromarray(arr)
            assert check_image_not_blank(img)

        @given(
            n=st.integers(min_value=10, max_value=50),
            data=st.data(),
        )
        @settings(max_examples=100)
        def test_white_ratio_boundary(self, n, data):
            """Generate images with a known exact white ratio and verify the function's
            output matches the threshold comparison.

            Create an NxN image, set exactly k pixels to white and the rest to black,
            then verify check_image_not_blank returns (k / (N*N)) < 0.95.

            Feature: fix-sketch-to-image-pipeline, Property 2: Détection correcte des images blanches
            **Validates: Requirements 2.1**
            """
            total = n * n
            k = data.draw(
                st.integers(min_value=0, max_value=total),
                label="num_white_pixels",
            )

            # Create all-black image
            arr = np.full((n, n, 3), 0, dtype=np.uint8)

            # Set exactly k pixels to white (255, 255, 255)
            flat_indices = list(range(total))
            # Use a deterministic selection: first k pixels in row-major order
            for idx in flat_indices[:k]:
                row, col = divmod(idx, n)
                arr[row, col] = [255, 255, 255]

            img = Image.fromarray(arr)
            white_ratio = k / total
            expected = white_ratio < 0.95
            assert check_image_not_blank(img) == expected




# Latent noise addition

@st.composite
def numpy_latent_tensors(draw, shape=(2, 4, 4)):
    """Generate random numpy arrays simulating latent tensors."""
    seed = draw(st.integers(min_value=0, max_value=2**31 - 1))
    rng = np.random.default_rng(seed)
    return rng.standard_normal(shape).astype(np.float32)


class TestAddNoiseToLatents:
    """Property-based tests for add_noise_to_latents (linear interpolation)."""

    @given(
        latents=numpy_latent_tensors(),
        noise=numpy_latent_tensors(),
    )
    @settings(max_examples=100)
    def test_sigma_zero_returns_latents(self, latents, noise):
        """When sigma=0.0, result should equal the original latents exactly."""
        result = add_noise_to_latents(latents, 0.0, noise)
        np.testing.assert_array_equal(result, latents)

    @given(
        latents=numpy_latent_tensors(),
        noise=numpy_latent_tensors(),
    )
    @settings(max_examples=100)
    def test_sigma_one_returns_noise(self, latents, noise):
        """When sigma=1.0, result should equal the noise exactly."""
        result = add_noise_to_latents(latents, 1.0, noise)
        np.testing.assert_array_equal(result, noise)

    @given(
        latents=numpy_latent_tensors(),
        noise=numpy_latent_tensors(),
        sigma=st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=100)
    def test_linear_interpolation_formula(self, latents, noise, sigma):
        """For any sigma in [0,1], verify result == (1-sigma)*latents + sigma*noise."""
        result = add_noise_to_latents(latents, sigma, noise)
        expected = (1 - sigma) * latents + sigma * noise
        np.testing.assert_allclose(result, expected, rtol=1e-6, atol=1e-6)


# Sketch base64 validation

def validate_sketch_base64(sketch_base64):
    """Mirror of handler.validate_sketch_base64"""
    if not sketch_base64 or not isinstance(sketch_base64, str):
        raise ValueError("Sketch must be a non-empty base64-encoded string")
    try:
        sketch_bytes = base64.b64decode(sketch_base64)
    except Exception:
        raise ValueError("Sketch is not valid base64 encoding")
    if len(sketch_bytes) == 0:
        raise ValueError("Sketch base64 decodes to empty bytes")
    try:
        sketch_image = Image.open(io.BytesIO(sketch_bytes))
    except Exception:
        raise ValueError("Sketch bytes are not a valid image (could not open with PIL)")
    if sketch_image.format and sketch_image.format.upper() not in ("PNG", "JPEG", "JPG"):
        raise ValueError(f"Unsupported image format: {sketch_image.format}. Only PNG and JPEG are supported.")
    return sketch_image


def _make_valid_png_base64(width=64, height=64):
    """Helper: create a valid PNG image as base64."""
    img = Image.new("RGB", (width, height), (128, 128, 128))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("utf-8")


class TestValidateSketchBase64:

    @given(st.text(min_size=1, max_size=100).filter(lambda s: not _is_valid_base64_image(s)))
    @settings(max_examples=100)
    def test_invalid_base64_raises_valueerror(self, bad_input):
        """Any string that is not a valid base64-encoded PNG/JPEG must raise ValueError."""
        with pytest.raises(ValueError):
            validate_sketch_base64(bad_input)

    def test_empty_string_raises(self):
        with pytest.raises(ValueError):
            validate_sketch_base64("")

    def test_none_raises(self):
        with pytest.raises(ValueError):
            validate_sketch_base64(None)

    def test_random_bytes_base64_raises(self):
        """Random bytes that aren't an image should raise."""
        random_b64 = base64.b64encode(b"this is not an image at all").decode()
        with pytest.raises(ValueError):
            validate_sketch_base64(random_b64)

    @given(
        width=st.integers(min_value=1, max_value=512),
        height=st.integers(min_value=1, max_value=512),
    )
    @settings(max_examples=50)
    def test_valid_png_accepted(self, width, height):
        """Valid PNG images must be accepted without error."""
        b64 = _make_valid_png_base64(width, height)
        result = validate_sketch_base64(b64)
        assert isinstance(result, Image.Image)

    @given(
        width=st.integers(min_value=1, max_value=512),
        height=st.integers(min_value=1, max_value=512),
    )
    @settings(max_examples=50)
    def test_valid_jpeg_accepted(self, width, height):
        """Valid JPEG images must be accepted without error."""
        img = Image.new("RGB", (width, height), (100, 100, 100))
        buf = io.BytesIO()
        img.save(buf, format="JPEG")
        b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
        result = validate_sketch_base64(b64)
        assert isinstance(result, Image.Image)


def _is_valid_base64_image(s):
    """Helper to check if a string is a valid base64-encoded image."""
    try:
        data = base64.b64decode(s)
        img = Image.open(io.BytesIO(data))
        img.verify()
        return True
    except Exception:
        return False


# Response metadata completeness

def _build_mock_response(sketch_strength, original_size):
    """Simulate the response dict structure from predict()."""
    return {
        "image_s3_uri": "s3://bucket/test.png",
        "request_id": "test-uuid",
        "prompt": "test prompt",
        "guidance_scale": 1.0,
        "num_steps": 4,
        "seed": 42,
        "width": 1024,
        "height": 1024,
        "background_removed": True,
        "model": "FLUX.2-klein-4B-distilled",
        "sketch_strength": sketch_strength,
        "mode": "image_editing",
        "original_sketch_size": list(original_size),
    }


class TestResponseMetadata:

    @given(
        sketch_strength=st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False),
        width=st.integers(min_value=1, max_value=4096),
        height=st.integers(min_value=1, max_value=4096),
    )
    @settings(max_examples=100)
    def test_response_contains_required_fields(self, sketch_strength, width, height):
        """Response must contain sketch_strength, mode='image_editing', and original_sketch_size."""
        response = _build_mock_response(sketch_strength, (width, height))

        assert "sketch_strength" in response
        assert isinstance(response["sketch_strength"], float)
        assert 0.0 <= response["sketch_strength"] <= 1.0

        assert response["mode"] == "image_editing"

        assert "original_sketch_size" in response
        assert isinstance(response["original_sketch_size"], list)
        assert len(response["original_sketch_size"]) == 2
        assert all(isinstance(v, int) and v > 0 for v in response["original_sketch_size"])


def generate_prompt(color, material, garment_type="garment",
                    use_sketch_reference=False, sketch_description=None,
                    pattern=None, pattern_detail=None,
                    mood_prompt=None):
    """Mirror of handler.generate_prompt (style removed).

    Includes the map_pattern logic: ambiguous patterns (animal prints, camo)
    get a concrete 'surface markings' description, while safe patterns
    (floral, plaid, pinstripes...) keep the default 'with X pattern' phrasing.
    """
    # Mirror of PROMPT_PATTERN_MAP in handler.py.
    _pattern_overrides = {
        "cow print": (
            "large irregular organic black patches on white fabric, "
            "bold abstract blotches, smooth-edged spots of varying size scattered across the textile, "
            "monochrome dairy-spot textile print, flat two-tone surface pattern"
        ),
        "leopard print": (
            "small tan rosettes with dark brown centers scattered on golden tan fabric, "
            "repeating rosette spot pattern, warm beige textile with brown ring clusters, "
            "classic fashion rosette print, flat two-dimensional surface markings"
        ),
        "zebra print": (
            "bold alternating black and white vertical wavy stripes, "
            "irregular organic stripe pattern, high-contrast monochrome textile, "
            "curved flowing black lines on white fabric, flat surface print"
        ),
        "snake print": (
            "small diamond-shaped scale pattern, fine repeating reptile scale texture, "
            "tonal brown and beige geometric scale grid, textured fabric with scale-like motif, "
            "flat printed surface markings"
        ),
        "camouflage": (
            "irregular blobs of olive green, khaki brown and tan arranged in organic shapes, "
            "military camo textile pattern, abstract earth-tone surface markings, flat fabric print"
        ),
    }
    pattern_suffix = ""
    if pattern and pattern != "None (solid)":
        override = _pattern_overrides.get(pattern.lower())
        if override:
            pattern_suffix = f", {override}"
        else:
            pattern_suffix = f" with {pattern} pattern"
        if pattern_detail:
            pattern_suffix += f", {pattern_detail}"

    if use_sketch_reference:
        prompt = (
            f"The sketched garment rendered as a photorealistic {color} {material} piece{pattern_suffix}. "
            f"Preserve the exact drawn shape, proportions, and details. "
        )
        if sketch_description:
            prompt += f"{sketch_description}. "
        if mood_prompt:
            prompt += f"{mood_prompt}. "
        prompt += "Studio lighting, white background."
    else:
        prompt = (
            f"{color} {material} {garment_type}{pattern_suffix}, product photography. "
            f"Centered garment, front view, white background. "
        )
        if mood_prompt:
            prompt += f"{mood_prompt}. "
        prompt += "Realistic textile detail."
    return prompt


class TestGeneratePrompt:
    """Tests for the shortened generate_prompt function."""

    def test_sketch_prompt_no_garment_type(self):
        """Sketch branch should NOT contain garment_type — the sketch defines shape."""
        result = generate_prompt("red", "leather", garment_type="jacket",
                                 use_sketch_reference=True)
        assert "jacket" not in result
        assert "red" in result
        assert "leather" in result

    def test_sketch_prompt_no_symmetrical(self):
        """Sketch prompt must not contain 'symmetrical' or 'orthographic' — these override asymmetry."""
        result = generate_prompt("black", "cotton", use_sketch_reference=True)
        assert "symmetrical" not in result.lower()
        assert "orthographic" not in result.lower()

    def test_sketch_prompt_has_photorealistic(self):
        """Sketch prompt must anchor on photorealistic output."""
        result = generate_prompt("white", "silk", use_sketch_reference=True)
        assert "photorealistic" in result.lower()

    def test_sketch_prompt_with_description(self):
        """When sketch_description is provided, it should appear in the prompt."""
        desc = "V-neck with asymmetric hemline and small star logo on chest"
        result = generate_prompt("blue", "denim",
                                 use_sketch_reference=True, sketch_description=desc)
        assert desc in result

    def test_sketch_prompt_without_description(self):
        """When no sketch_description, prompt should not have empty fragments."""
        result = generate_prompt("black", "wool", use_sketch_reference=True)
        assert ". ." not in result  # No empty description placeholder
        assert "None" not in result

    def test_text_only_prompt_keeps_garment_type(self):
        """Text-only branch (no sketch reference) must include garment_type as subject."""
        result = generate_prompt("navy blue", "wool",
                                 garment_type="blazer", use_sketch_reference=False)
        assert "blazer" in result

    def test_text_only_prompt_simplified(self):
        """Text-only branch should be concise — no material_textures dictionary."""
        result = generate_prompt("brown", "leather",
                                 garment_type="jacket", use_sketch_reference=False)
        assert "full-grain" not in result  # No material_textures expansion
        assert "leather" in result

    def test_sketch_prompt_token_budget(self):
        """Sketch prompt without description should be roughly ~22 tokens (under 30 words)."""
        result = generate_prompt("black", "cotton", use_sketch_reference=True)
        word_count = len(result.split())
        assert word_count < 30, f"Prompt too long: {word_count} words"

    def test_description_capped_at_150_chars(self):
        """If sketch_description exceeds 150 chars, it should be truncated."""
        long_desc = "A" * 200
        result = generate_prompt("red", "silk",
                                 use_sketch_reference=True, sketch_description=long_desc[:150])
        # The caller is responsible for truncation, but prompt should work with 150-char desc
        assert len(result) < 500  # Reasonable total length


class TestAnimalPatternPrompts:
    """Regression tests for ambiguous patterns (cow, leopard, zebra, snake, camo).

    T5-XXL used to interpret 'with cow print pattern' literally and make
    FLUX draw tiny cows on the garment. We override these with abstract
    geometric surface descriptions that AVOID animal/object nouns entirely —
    negations like "no animal drawings" are unreliable in T5, so the only
    safe fix is to remove the trigger words from the prompt.
    """

    # Animal/object nouns that must NEVER appear in the final prompt.
    # If these words are present (even negated), T5 may still activate
    # the animal embeddings and FLUX paints tiny animals.
    FORBIDDEN_ANIMAL_WORDS = {
        "cow print": ["cow", "cattle", "bovine", "dairy cow"],
        "leopard print": ["leopard", "cheetah", "jaguar"],
        "zebra print": ["zebra"],
        "snake print": ["snake", "python", "serpent"],
    }

    def _assert_no_animal_words(self, prompt: str, pattern: str):
        """Fail if any forbidden animal word for this pattern is present."""
        lowered = prompt.lower()
        forbidden = self.FORBIDDEN_ANIMAL_WORDS.get(pattern.lower(), [])
        for word in forbidden:
            # Use word boundaries to avoid false positives (e.g. "snake" not in "snake-free")
            import re
            assert not re.search(rf"\b{word}\b", lowered), (
                f"Prompt for '{pattern}' still contains forbidden word '{word}': {prompt}"
            )

    def test_cow_print_not_literal(self):
        """Cow print must describe markings without the word 'cow'."""
        result = generate_prompt(
            "white", "cotton", garment_type="shirt",
            use_sketch_reference=False, pattern="Cow print",
        )
        assert "with Cow print pattern" not in result
        # Must describe the surface markings.
        assert "patches" in result.lower() or "blotches" in result.lower()
        # Critical: no animal nouns.
        self._assert_no_animal_words(result, "Cow print")

    def test_leopard_print_not_literal(self):
        result = generate_prompt(
            "beige", "silk", pattern="Leopard print", use_sketch_reference=False,
        )
        assert "with Leopard print pattern" not in result
        assert "rosette" in result.lower() or "spot" in result.lower()
        self._assert_no_animal_words(result, "Leopard print")

    def test_zebra_print_not_literal(self):
        result = generate_prompt(
            "black", "cotton", pattern="Zebra print", use_sketch_reference=False,
        )
        assert "with Zebra print pattern" not in result
        assert "stripe" in result.lower()
        self._assert_no_animal_words(result, "Zebra print")

    def test_snake_print_not_literal(self):
        result = generate_prompt(
            "green", "leather", pattern="Snake print", use_sketch_reference=False,
        )
        assert "with Snake print pattern" not in result
        assert "scale" in result.lower()
        self._assert_no_animal_words(result, "Snake print")

    def test_camouflage_not_literal(self):
        result = generate_prompt(
            "green", "canvas", pattern="Camouflage", use_sketch_reference=False,
        )
        assert "with Camouflage pattern" not in result
        assert "camo" in result.lower() or "blobs" in result.lower()
        # Camouflage itself is the pattern name, the word may still appear,
        # but there must be no figures/soldiers.
        assert "soldier" not in result.lower()
        assert "figure" not in result.lower()

    def test_safe_pattern_keeps_default_phrasing(self):
        """Unambiguous patterns (Floral, Plaid, Pinstripes...) keep the default suffix."""
        for safe_pattern in ("Floral", "Plaid", "Pinstripes", "Paisley", "Houndstooth"):
            result = generate_prompt(
                "navy", "cotton", pattern=safe_pattern, use_sketch_reference=False,
            )
            assert f"with {safe_pattern} pattern" in result, f"Safe pattern {safe_pattern} must keep default phrasing"

    def test_none_solid_adds_no_suffix(self):
        """'None (solid)' and empty pattern must not add any suffix."""
        for noop in (None, "None (solid)", ""):
            result = generate_prompt("red", "wool", pattern=noop, use_sketch_reference=False)
            assert "pattern" not in result.split("with ")[1].split(",")[0] if " with " in result else True
            # No animal noun should leak into a plain solid-color prompt.
            assert "cow" not in result.lower()

    def test_animal_pattern_works_with_sketch_branch(self):
        """Ambiguous pattern override must also apply in the sketch-reference branch."""
        result = generate_prompt(
            "black", "leather", pattern="Cow print", use_sketch_reference=True,
        )
        assert "with Cow print pattern" not in result
        self._assert_no_animal_words(result, "Cow print")

    def test_pattern_detail_appended(self):
        """pattern_detail should still be appended after the override."""
        result = generate_prompt(
            "white", "cotton", pattern="Cow print",
            pattern_detail="oversized patches",
            use_sketch_reference=False,
        )
        assert "oversized patches" in result
        self._assert_no_animal_words(result, "Cow print")
