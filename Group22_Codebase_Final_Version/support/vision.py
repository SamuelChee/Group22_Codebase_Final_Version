"""Bounded validation for employee-supplied screenshots sent to the local model."""
import base64

IMAGE_TYPES = ('png', 'jpg', 'jpeg', 'webp')
MIME = {'png': 'image/png', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'webp': 'image/webp'}
MAX_FILES = 3
MAX_BYTES = 5_000_000


def _suffix(name):
    return name.rsplit('.', 1)[-1].lower() if '.' in (name or '') else ''


def image_payload(files):
    """Return ``(attachments, errors)``; attachments carry a data URL for model and UI."""
    files = list(files or [])
    attachments, errors = [], []
    if len(files) > MAX_FILES:
        errors.append(f'Attach up to {MAX_FILES} images per message.')
    for item in files[:MAX_FILES]:
        name = getattr(item, 'name', 'image') or 'image'
        suffix = _suffix(name)
        mime = (getattr(item, 'type', '') or '').lower() or MIME.get(suffix, '')
        if suffix not in IMAGE_TYPES or mime not in MIME.values():
            errors.append(f'{name}: only PNG, JPEG, or WebP images are supported.')
            continue
        try:
            data = item.getvalue()
        except Exception:
            errors.append(f'{name}: the image could not be read.')
            continue
        if not data:
            errors.append(f'{name}: the image is empty.')
            continue
        if len(data) > MAX_BYTES:
            errors.append(f'{name}: images must be smaller than 5 MB.')
            continue
        attachments.append({'name': name, 'mime': mime, 'bytes': len(data), 'data': data,
                            'data_url': 'data:' + mime + ';base64,' + base64.b64encode(data).decode('ascii')})
    return attachments, errors


def model_images(attachments):
    return [item['data_url'] for item in attachments or []]
