import os
import cv2
import numpy as np
from PIL import Image

try:
    from transformers import BlipProcessor, BlipForConditionalGeneration
except ImportError:
    BlipProcessor = None
    BlipForConditionalGeneration = None

_BLIP_PROCESSOR = None
_BLIP_MODEL = None


def _get_blip():
    global _BLIP_PROCESSOR, _BLIP_MODEL
    if _BLIP_PROCESSOR is not None and _BLIP_MODEL is not None:
        return _BLIP_PROCESSOR, _BLIP_MODEL
    if BlipProcessor is None or BlipForConditionalGeneration is None:
        return None, None

    model_id = os.getenv("VISION_MODEL", "Salesforce/blip-image-captioning-base")
    try:
        try:
            _BLIP_PROCESSOR = BlipProcessor.from_pretrained(model_id, local_files_only=True)
            _BLIP_MODEL = BlipForConditionalGeneration.from_pretrained(model_id, local_files_only=True)
        except Exception:
            _BLIP_PROCESSOR = BlipProcessor.from_pretrained(model_id)
            _BLIP_MODEL = BlipForConditionalGeneration.from_pretrained(model_id)
    except Exception as e:
        print(f"[Vision] BLIP load warning: {e}")
        return None, None
    return _BLIP_PROCESSOR, _BLIP_MODEL


def analyze_image(img_path: str) -> str:
    """
    Generate a descriptive clinical visual analysis using:
      1. HuggingFace BLIP Vision Transformer (natural-language scene/symptom description)
      2. OpenCV quantitative visual metrics (lighting, redness coverage, texture variance)
    """
    try:
        pil_img = Image.open(img_path).convert("RGB")
    except Exception:
        return "Could not decode the uploaded image file."

    img = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
    height, width = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    brightness = float(np.mean(gray))
    contrast = float(np.std(gray))
    texture_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())

    # Redness / erythema estimation (BGR: index 2 is Red)
    b, g, r = cv2.split(img.astype("float32"))
    red_excess = r - 0.5 * (g + b)
    red_dominance = float(np.mean(red_excess))
    red_area_pct = float(np.mean(red_excess > 25.0) * 100.0)

    cues = []
    if brightness < 75:
        cues.append("underexposed/dark lighting")
    elif brightness > 210:
        cues.append("overexposed/bright lighting")
    else:
        cues.append("balanced lighting")

    if contrast < 25:
        cues.append("low visual contrast")
    if red_dominance > 20 or red_area_pct > 15:
        cues.append(f"elevated redness/erythema tone (~{red_area_pct:.1f}% of frame)")
    if texture_var > 250:
        cues.append("noticeable surface texture/irregularity")

    # Transformer Vision Captioning
    vision_desc = ""
    processor, model = _get_blip()
    if processor is not None and model is not None:
        try:
            inputs = processor(pil_img, return_tensors="pt")
            out = model.generate(**inputs, max_new_tokens=55)
            caption = processor.decode(out[0], skip_special_tokens=True).strip()

            cond_inputs = processor(pil_img, text="a close up photo showing", return_tensors="pt")
            cond_out = model.generate(**cond_inputs, max_new_tokens=55)
            detail_caption = processor.decode(cond_out[0], skip_special_tokens=True).strip()

            vision_desc = f"Visual Description: {caption} ({detail_caption}). "
        except Exception as e:
            print(f"[Vision] BLIP inference warning: {e}")

    return (
        f"{vision_desc}"
        f"Technical Visual Cues ({width}x{height}px): {', '.join(cues)}. "
        "Note: Automated visual observations are preliminary and require clinician evaluation."
    )
