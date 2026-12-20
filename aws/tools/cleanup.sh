#!/bin/bash
# Delete everything the CS489 stack created (run in CloudShell). The bucket is versioned, so all versions are removed first.
export AWS_DEFAULT_REGION=us-east-1
source ~/cs489_env 2>/dev/null
B=${B:-$(aws cloudformation describe-stacks --stack-name cs489-dfp --query "Stacks[0].Outputs[?OutputKey=='Bucket'].OutputValue" --output text)}
echo "Emptying bucket $B (all versions)..."
python3 - "$B" <<'PY'
import sys, boto3
b = boto3.resource("s3").Bucket(sys.argv[1])
try:
    b.object_versions.delete()
except Exception as e:
    print("note:", e)
PY
echo "Deleting stack cs489-dfp (about 5 minutes)..."
aws cloudformation delete-stack --stack-name cs489-dfp
aws cloudformation wait stack-delete-complete --stack-name cs489-dfp && echo "Deleted." || echo "Check the CloudFormation console for the delete status."
