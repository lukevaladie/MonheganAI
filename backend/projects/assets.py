"""Where asset bytes are kept: Cloudflare R2, or a local folder in development.

Uploads never pass through the MCP server. The platform hands out a link and
the bytes go straight to storage.
"""

from pathlib import Path
from tempfile import NamedTemporaryFile

import boto3
from botocore.config import Config
from django.conf import settings
from django.core import signing

UPLOAD_SALT = "monhegan.asset-upload"
UPLOAD_MAX_AGE = 15 * 60


def uses_r2():
    return bool(settings.R2_BUCKET and settings.R2_ACCESS_KEY_ID and settings.R2_SECRET_ACCESS_KEY)


def _client():
    return boto3.client(
        "s3",
        endpoint_url=settings.R2_ENDPOINT_URL,
        aws_access_key_id=settings.R2_ACCESS_KEY_ID,
        aws_secret_access_key=settings.R2_SECRET_ACCESS_KEY,
        region_name="auto",
        config=Config(signature_version="s3v4"),
    )


def key(asset):
    return f"games/{asset.project_id}/{asset.public_id}/{asset.name}"


def local_path(asset):
    return settings.ASSET_ROOT / str(asset.project_id) / asset.public_id / asset.name


def upload_url(asset):
    """A link that accepts one PUT of exactly this asset's size and type."""
    if uses_r2():
        return _client().generate_presigned_url(
            "put_object",
            Params={
                "Bucket": settings.R2_BUCKET,
                "Key": key(asset),
                "ContentType": asset.content_type,
                "ContentLength": asset.size,
            },
            ExpiresIn=UPLOAD_MAX_AGE,
        )
    token = signing.dumps(asset.pk, salt=UPLOAD_SALT)
    return f"{settings.PLATFORM_ORIGIN}/api/asset-uploads/{token}"


def read_upload_token(token):
    try:
        return signing.loads(token, salt=UPLOAD_SALT, max_age=UPLOAD_MAX_AGE)
    except signing.BadSignature:
        return None


def open_snapshot(asset, digest):
    if uses_r2():
        path = key(asset) + (".checked/" + digest if digest else "")
        return _client().get_object(Bucket=settings.R2_BUCKET, Key=path)["Body"]
    path = local_path(asset)
    return (path.parent / (".checked-" + digest) if digest else path).open("rb")


def save_snapshot(asset, digest, data):
    if uses_r2():
        _client().put_object(Bucket=settings.R2_BUCKET, Key=key(asset) + ".checked/" + digest, Body=data)
    else:
        path = local_path(asset).parent / (".checked-" + digest)
        with NamedTemporaryFile(dir=path.parent, delete=False) as copy:
            copy.write(data)
        Path(copy.name).replace(path)


def copy_asset(source, target, digest=""):
    if uses_r2():
        _client().copy_object(Bucket=settings.R2_BUCKET, Key=key(target),
                              CopySource={"Bucket": settings.R2_BUCKET, "Key": key(source) + (".checked/" + digest if digest else "")})
    else:
        import shutil
        destination = local_path(target)
        destination.parent.mkdir(parents=True, exist_ok=True)
        original = local_path(source)
        shutil.copyfile(original.parent / (".checked-" + digest) if digest else original, destination)


def delete_snapshots(asset):
    if uses_r2():
        client = _client()
        for page in client.get_paginator("list_objects_v2").paginate(Bucket=settings.R2_BUCKET, Prefix=key(asset) + ".checked/"):
            objects = [{"Key": entry["Key"]} for entry in page.get("Contents", [])]
            if objects:
                client.delete_objects(Bucket=settings.R2_BUCKET, Delete={"Objects": objects})
    else:
        for path in local_path(asset).parent.glob(".checked-*"):
            path.unlink(missing_ok=True)


def delete(asset):
    """Remove an asset's bytes. Failing to reach storage does not block removing the record."""
    if uses_r2():
        try:
            _client().delete_object(Bucket=settings.R2_BUCKET, Key=key(asset))
        except Exception:  # noqa: BLE001 - the record goes either way; a stray object is harmless
            pass
        return
    path = local_path(asset)
    if path.is_file():
        path.unlink()
