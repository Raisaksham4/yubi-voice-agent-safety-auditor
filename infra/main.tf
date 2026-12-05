terraform {
  required_version = ">= 1.14.0, < 2.0.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 6.75.0"
    }
  }
}

variable "aws_region" {
  description = "Region for S3 input audio and Amazon Transcribe."
  type        = string
  default     = "ap-south-1"
}

provider "aws" {
  region = var.aws_region
}

data "aws_caller_identity" "current" {}

resource "aws_s3_bucket" "audio" {
  bucket_prefix = "yubi-voice-audio-"
  force_destroy = false

  tags = {
    Project = "yubi-voice-agent-safety-auditor"
    Purpose = "transcribe-input"
  }
}

resource "aws_s3_bucket_public_access_block" "audio" {
  bucket                  = aws_s3_bucket.audio.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "audio" {
  bucket = aws_s3_bucket.audio.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "audio" {
  bucket = aws_s3_bucket.audio.id

  rule {
    id     = "expire-project-audio-and-transcripts"
    status = "Enabled"

    filter {}

    expiration {
      days = 7
    }
  }
}

data "aws_iam_policy_document" "transcribe_read" {
  statement {
    sid     = "AllowTranscribeReadInput"
    effect  = "Allow"
    actions = ["s3:GetObject"]

    resources = ["${aws_s3_bucket.audio.arn}/inputs/*"]

    principals {
      type        = "Service"
      identifiers = ["transcribe.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [data.aws_caller_identity.current.account_id]
    }

    condition {
      test     = "ArnLike"
      variable = "aws:SourceArn"
      values   = ["arn:aws:transcribe:${var.aws_region}:${data.aws_caller_identity.current.account_id}:transcription-job/*"]
    }
  }

  statement {
    sid     = "AllowTranscribeWriteTranscript"
    effect  = "Allow"
    actions = ["s3:PutObject"]

    resources = ["${aws_s3_bucket.audio.arn}/transcripts/*"]

    principals {
      type        = "Service"
      identifiers = ["transcribe.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [data.aws_caller_identity.current.account_id]
    }

    condition {
      test     = "ArnLike"
      variable = "aws:SourceArn"
      values   = ["arn:aws:transcribe:${var.aws_region}:${data.aws_caller_identity.current.account_id}:transcription-job/*"]
    }
  }
}

resource "aws_s3_bucket_policy" "transcribe_read" {
  bucket = aws_s3_bucket.audio.id
  policy = data.aws_iam_policy_document.transcribe_read.json

  depends_on = [aws_s3_bucket_public_access_block.audio]
}

output "audio_bucket_name" {
  value       = aws_s3_bucket.audio.id
  description = "Pass this to --bucket when running src.aws_audio."
}

output "aws_region" {
  value = var.aws_region
}
