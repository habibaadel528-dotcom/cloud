#!/bin/bash
# CS489 Phase 2 - full AWS deployment, one command in CloudShell (us-east-1, AWS Academy sandbox).
# Creates the CloudFormation stack "cs489-dfp": VPC with public + private subnets in 2 AZs, IGW, NAT,
# versioned S3 bucket, ALB + Auto Scaling group (2-4 x t3.micro), Lambda fleet scoring, CloudWatch dashboard and alarms.
set -u
export AWS_DEFAULT_REGION=us-east-1
cd ~ && rm -rf ~/cs489 && base64 -d <<'B64END' | tar xzf -
