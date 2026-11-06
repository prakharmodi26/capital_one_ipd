"""The one shared image-preparation step and the thumbnail cut from it."""

import io
import json

import pytest
from PIL import Image, ImageCms
from PIL.TiffImagePlugin import IFDRational

from shared import image_prep
from shared.image_prep import ImageRejected, prepare, thumbnail_jpeg


def encode(image, fmt="JPEG", **options):
    output = io.BytesIO()
    image.save(output, format=fmt, **options)
    return output.getvalue()


def decode(data):
    return Image.open(io.BytesIO(data))


def exif_with(orientation=None, **extra):
    exif = Image.Exif()
    if orientation:
        exif[0x0112] = orientation
    exif[0x010E] = "A private description"  # ImageDescription
    exif[0x013B] = "Jane Photographer"  # Artist
    exif[0x0131] = "SecretEditor 9"  # Software
    exif[0x010F] = "SecretCam"  # Make
    exif[0x0110] = "X100"  # Model
    exif[0x8769] = {0x829D: 2.8, 0xA405: 35, 0x8827: 400, 0x829A: 0.01, 0x9209: 16, **extra}
    exif[0x8825] = {1: "N", 2: (40.0, 26.0, 46.0)}  # GPS
    return exif


def test_exif_orientation_is_applied_to_the_pixels_and_the_size():
    data = encode(Image.new("RGB", (40, 20), "red"), exif=exif_with(orientation=6))
    prepared = prepare(data)
    assert prepared.rgb.size == (20, 40)  # rotated upright
    assert prepared.model_size == (20, 40)
    assert prepared.info["oriented_size"] == [20, 40]
    assert prepared.metadata["orientation"] == 6
    assert prepared.metadata["width"] == 40 and prepared.metadata["height"] == 20  # as stored


def test_the_longest_side_is_capped_and_small_images_are_never_enlarged():
    big = prepare(encode(Image.new("RGB", (3000, 1000), "grey")))
    assert big.model_size == (1024, 341)
    assert big.rgb.size == (3000, 1000)  # measurements will use the full prepared raster
    small = prepare(encode(Image.new("RGB", (300, 200), "grey")))
    assert small.model_size == (300, 200)


def test_the_cap_and_the_jpeg_quality_come_from_settings(settings):
    data = encode(Image.new("RGB", (2000, 1500), "grey"))
    settings.VISION_MODEL_IMAGE_MAX_SIDE = 512
    assert prepare(data).model_size == (512, 384)
    settings.VISION_MODEL_IMAGE_MAX_SIDE = 1024
    noisy = Image.effect_noise((600, 600), 80).convert("RGB")
    sizes = []
    for quality in (50, 95):
        settings.VISION_MODEL_IMAGE_JPEG_QUALITY = quality
        sizes.append(len(prepare(encode(noisy, quality=100)).model_jpeg))
    assert sizes[0] < sizes[1]


def test_the_model_copy_is_a_jpeg_without_any_metadata():
    data = encode(Image.new("RGB", (64, 64), "blue"), exif=exif_with(), icc_profile=srgb_icc())
    copy = decode(prepare(data).model_jpeg)
    assert copy.format == "JPEG"
    assert not copy.getexif()
    assert "icc_profile" not in copy.info and "exif" not in copy.info
    assert b"Exif" not in prepare(data).model_jpeg[:64]
    assert b"SecretCam" not in prepare(data).model_jpeg


def test_only_whitelisted_numbers_and_enumerated_values_are_kept():
    data = encode(Image.new("RGB", (60, 40), "white"), exif=exif_with(orientation=1))
    metadata = prepare(data).metadata
    assert metadata["focal_length_35mm_equivalent_mm"] == 35
    assert metadata["f_number"] == pytest.approx(2.8)
    assert metadata["iso"] == 400
    assert metadata["exposure_seconds"] == pytest.approx(0.01)
    assert metadata["flash_code"] == 16
    assert metadata["format"] == "JPEG" and metadata["mode"] == "RGB"
    assert metadata["aspect_ratio"] == 1.5 and metadata["megapixels"] == 0.0
    flat = json.dumps(metadata)
    for secret in ("SecretCam", "X100", "SecretEditor", "Jane", "private description", "GPS"):
        assert secret not in flat
    assert set(metadata) <= {
        "format", "width", "height", "mode", "bit_depth", "aspect_ratio", "megapixels",
        "orientation", "has_icc_profile", "color_space", "has_alpha", "has_camera_data",
        "focal_length_mm",
        "focal_length_35mm_equivalent_mm", "f_number", "exposure_seconds", "iso", "flash_code",
    }  # fmt: skip


def test_a_missing_metadata_field_is_absent_never_guessed():
    metadata = prepare(encode(Image.new("RGB", (50, 50), "white"))).metadata
    assert "iso" not in metadata and "f_number" not in metadata
    assert metadata["orientation"] is None and metadata["has_icc_profile"] is False


def test_an_undefined_zero_over_zero_capture_value_is_absent():
    exif = exif_with(orientation=1)
    exif[0x8769] = {0x829D: IFDRational(0, 0), 0x920A: IFDRational(0, 0), 0x8827: 200}
    metadata = prepare(encode(Image.new("RGB", (30, 20), "white"), exif=exif)).metadata
    assert "f_number" not in metadata and "focal_length_mm" not in metadata
    assert metadata["iso"] == 200
    json.dumps(metadata, allow_nan=False)  # storable as JSONB


def srgb_icc():
    return ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()


def test_an_icc_profile_is_converted_to_srgb_and_a_broken_one_is_not_fatal():
    with_profile = prepare(encode(Image.new("RGB", (30, 30), "orange"), icc_profile=srgb_icc()))
    assert with_profile.info["color_management"] == "icc_converted_to_srgb"
    assert with_profile.metadata["has_icc_profile"] is True
    broken = prepare(encode(Image.new("RGB", (30, 30), "orange"), icc_profile=b"not a profile"))
    assert broken.info["color_management"] == "invalid_icc_assumed_srgb"
    plain = prepare(encode(Image.new("RGB", (30, 30), "orange")))
    assert plain.info["color_management"] == "assumed_srgb_no_profile"


def test_transparency_is_composited_on_white():
    rgba = Image.new("RGBA", (20, 20), (255, 0, 0, 0))
    rgba.putpixel((0, 0), (0, 0, 255, 255))
    prepared = prepare(encode(rgba, "PNG"))
    assert prepared.rgb.getpixel((10, 10)) == (255, 255, 255)  # transparent becomes white
    assert prepared.rgb.getpixel((0, 0)) == (0, 0, 255)
    assert prepared.rgb.mode == "RGB"
    assert prepared.info["alpha_fraction_below_opaque"] == pytest.approx(399 / 400)
    assert prepared.metadata["has_alpha"] is True


def test_palette_and_sixteen_bit_pngs_are_prepared():
    palette = Image.new("P", (16, 16), 1)
    palette.putpalette([0, 0, 0, 200, 30, 30] + [0] * 762)
    palette.info["transparency"] = 0
    assert prepare(encode(palette, "PNG")).rgb.mode == "RGB"
    sixteen = Image.new("I;16", (16, 16), 40000)
    prepared = prepare(encode(sixteen, "PNG"))
    assert prepared.metadata["bit_depth"] == 16
    assert all(abs(channel - 155) <= 1 for channel in prepared.rgb.getpixel((3, 3)))


def test_other_formats_and_garbage_are_rejected():
    for data in (b"", b"not an image", encode(Image.new("RGB", (8, 8)), "GIF")):
        with pytest.raises(ImageRejected):
            prepare(data)


def test_the_thumbnail_is_a_small_metadata_free_jpeg_cut_from_the_prepared_raster():
    data = encode(Image.new("RGB", (4000, 3000), "teal"), exif=exif_with(orientation=6))
    thumb = decode(thumbnail_jpeg(prepare(data)))
    assert thumb.format == "JPEG"
    assert thumb.size == (240, 320)  # oriented upright, longest side 320
    assert not thumb.getexif()
    tiny = decode(thumbnail_jpeg(prepare(encode(Image.new("RGB", (100, 50))))))
    assert tiny.size == (100, 50)  # never enlarged


def test_prep_version_is_part_of_the_derived_names():
    from modules.submissions import derivatives

    assert image_prep.PREP_VERSION in derivatives.model_copy_name()
    assert image_prep.PREP_VERSION in derivatives.thumbnail_name()


def test_the_guideline_test_and_the_worker_send_the_model_the_same_pixels():
    from django.core.files.uploadedfile import SimpleUploadedFile

    from modules.analysis import temporary_tests

    data = encode(Image.new("RGB", (3000, 2000), "olive"), exif=exif_with(orientation=6))
    url, _hash = temporary_tests.normalize_image(SimpleUploadedFile("a.jpg", data, "image/jpeg"))
    assert url == prepare(data).data_url()
    assert decode_data_url(url).size == (683, 1024)  # oriented and capped by the same setting


def decode_data_url(url):
    import base64

    return decode(base64.b64decode(url.split(",")[1]))


def test_the_colour_space_is_an_enumerated_name_never_profile_text():
    srgb = prepare(encode(Image.new("RGB", (20, 20)), icc_profile=srgb_icc())).metadata
    assert srgb["color_space"] == "sRGB"
    other = ImageCms.ImageCmsProfile(ImageCms.createProfile("LAB")).tobytes()
    assert (
        prepare(encode(Image.new("RGB", (20, 20)), icc_profile=other)).metadata["color_space"]
        == "other"
    )
    assert (
        prepare(encode(Image.new("RGB", (20, 20)), icc_profile=b"junk")).metadata["color_space"]
        == "other"
    )
    assert prepare(encode(Image.new("RGB", (20, 20)))).metadata["color_space"] is None
    tagged = Image.Exif()
    tagged[0xA001] = 1  # EXIF ColorSpace = sRGB, no profile embedded
    assert (
        prepare(encode(Image.new("RGB", (20, 20)), exif=tagged)).metadata["color_space"] == "sRGB"
    )


def test_has_camera_data_is_true_for_capture_settings_or_a_named_camera_only():
    full = prepare(encode(Image.new("RGB", (20, 20)), exif=exif_with())).metadata
    assert full["has_camera_data"] is True
    orientation_only = Image.Exif()
    orientation_only[0x0112] = 1
    assert (
        prepare(encode(Image.new("RGB", (20, 20)), exif=orientation_only)).metadata[
            "has_camera_data"
        ]
        is False
    )
    assert prepare(encode(Image.new("RGB", (20, 20)))).metadata["has_camera_data"] is False
