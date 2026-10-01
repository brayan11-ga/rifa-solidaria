import uuid
from pathlib import Path
from urllib.parse import urlparse

from app.core.config import settings


def _s3_client():
    # Keep the local SQLite/test install lightweight; boto3 is only loaded when
    # the deployment explicitly selects S3-compatible object storage.
    import boto3
    from botocore.config import Config

    return boto3.client(
        "s3",
        endpoint_url=settings.RECEIPT_S3_ENDPOINT_URL,
        region_name=settings.RECEIPT_S3_REGION,
        aws_access_key_id=settings.RECEIPT_S3_ACCESS_KEY_ID,
        aws_secret_access_key=settings.RECEIPT_S3_SECRET_ACCESS_KEY,
        config=Config(s3={"addressing_style": "path"}),
    )


def store_receipt(content: bytes, extension: str) -> str:
    object_key = f"receipts/{uuid.uuid4().hex}{extension}"
    if settings.RECEIPT_STORAGE_BACKEND == "s3":
        _s3_client().put_object(
            Bucket=settings.RECEIPT_S3_BUCKET,
            Key=object_key,
            Body=content,
            ContentLength=len(content),
        )
        return f"s3://{settings.RECEIPT_S3_BUCKET}/{object_key}"

    settings.RECEIPT_STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    file_path = settings.RECEIPT_STORAGE_DIR / f"{uuid.uuid4().hex}{extension}"
    file_path.write_bytes(content)
    return str(file_path.resolve())


def read_receipt_object(location: str) -> bytes:
    parsed = urlparse(location)
    if parsed.scheme != "s3" or parsed.netloc != settings.RECEIPT_S3_BUCKET or not parsed.path.lstrip("/"):
        raise FileNotFoundError("Invalid receipt object reference")
    result = _s3_client().get_object(Bucket=parsed.netloc, Key=parsed.path.lstrip("/"))
    return result["Body"].read()


def delete_receipt_object(location: str) -> None:
    parsed = urlparse(location)
    if parsed.scheme == "s3":
        if parsed.netloc == settings.RECEIPT_S3_BUCKET and parsed.path.lstrip("/"):
            _s3_client().delete_object(Bucket=parsed.netloc, Key=parsed.path.lstrip("/"))
        return
    Path(location).unlink(missing_ok=True)
