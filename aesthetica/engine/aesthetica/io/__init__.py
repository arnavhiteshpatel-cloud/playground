"""Input decoding (Core Engine): still images (JPEG/PNG/HEIC/WebP/TIFF/BMP/GIF) and video frame sampling.

Entry points (ARCHITECTURE §8):
    load_image(path) -> ImageInput
    load_video_frames(path, max_frames, strategy) -> (list[ImageInput], meta)
"""
from .image import load_image, sniff_format, is_video_path, IMAGE_EXTS, VIDEO_EXTS, MIN_SIDE_PX  # noqa: F401
from .video import load_video_frames, probe_video  # noqa: F401
from .exif import extract_exif, phone_camera_hint, is_phone  # noqa: F401
