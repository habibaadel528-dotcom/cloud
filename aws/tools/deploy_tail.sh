B64END
cd ~/cs489
ACCT=$(aws sts get-caller-identity --query Account --output text)
STAMP=$(date -u +%m%d%H%M)
B=cs489-dfp-$ACCT-$STAMP
LABROLE=$(aws iam get-role --role-name LabRole --query Role.Arn --output text 2>/dev/null || echo arn:aws:iam::$ACCT:role/LabRole)
STACK=cs489-dfp
say(){ echo; echo "== $(date -u +%H:%M:%S) $*"; }

if aws cloudformation describe-stacks --stack-name $STACK >/dev/null 2>&1; then
  say "Stack $STACK already exists - delete it first with: bash ~/cs489/tools/cleanup.sh"; exit 1
fi

say "1/6 Creating CloudFormation stack $STACK (bucket $B) - about 6-8 minutes"
aws cloudformation create-stack --stack-name $STACK --template-body file://cfn/stack.yaml \
  --capabilities CAPABILITY_IAM \
  --parameters ParameterKey=BucketName,ParameterValue=$B ParameterKey=CreateRoles,ParameterValue=false \
               ParameterKey=LabRoleArn,ParameterValue=$LABROLE ParameterKey=UseNat,ParameterValue=true \
  --tags Key=Project,Value=CS489 --query StackId --output text || exit 1
echo "B=$B; STACK=$STACK" > ~/cs489_env

say "2/6 Waiting for the bucket, then uploading the app bundle, templates and results"
for i in $(seq 1 60); do
  st=$(aws cloudformation describe-stack-resource --stack-name $STACK --logical-resource-id DataBucket --query StackResourceDetail.ResourceStatus --output text 2>/dev/null)
  [ "$st" = CREATE_COMPLETE ] && break
  ss=$(aws cloudformation describe-stacks --stack-name $STACK --query Stacks[0].StackStatus --output text)
  case $ss in *ROLLBACK*|*FAILED*) say "Stack failed:"; aws cloudformation describe-stack-events --stack-name $STACK --query "StackEvents[?contains(ResourceStatus,'FAILED')].[LogicalResourceId,ResourceStatusReason]" --output text | head; exit 1;; esac
  sleep 10
done
tar czf /tmp/bundle.tgz app && aws s3 cp /tmp/bundle.tgz s3://$B/app/bundle.tgz --only-show-errors
aws s3 cp cfn/stack.yaml s3://$B/code/cfn/stack.yaml --only-show-errors
aws s3 cp lambda/fleet_scoring.py s3://$B/code/lambda/fleet_scoring.py --only-show-errors
aws s3 cp results s3://$B/results/phase2/ --recursive --only-show-errors
echo "uploaded: app/bundle.tgz, code/, results/phase2/"

say "3/6 Waiting for the stack to finish (NAT gateway and load balancer take a few minutes)"
if ! aws cloudformation wait stack-create-complete --stack-name $STACK; then
  say "Stack failed:"; aws cloudformation describe-stack-events --stack-name $STACK --query "StackEvents[?contains(ResourceStatus,'FAILED')].[LogicalResourceId,ResourceStatusReason]" --output text | head; exit 1
fi
out(){ aws cloudformation describe-stacks --stack-name $STACK --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text; }
URL=$(out ApiUrl); DASH=$(out Dashboard)
echo "B=$B; STACK=$STACK; URL=$URL" > ~/cs489_env

say "4/6 Waiting for the API servers in both Availability Zones to pass health checks"
TG=$(aws elbv2 describe-target-groups --names cs489-dfp-ec2 --query TargetGroups[0].TargetGroupArn --output text)
for i in $(seq 1 60); do
  h=$(aws elbv2 describe-target-health --target-group-arn $TG --query "length(TargetHealthDescriptions[?TargetHealth.State=='healthy'])" --output text)
  echo "  healthy targets: $h/2"; [ "$h" -ge 2 ] 2>/dev/null && break; sleep 15
done
curl -s $URL/health; echo

say "5/6 Lambda: uploading a fleet file to s3://$B/input/ (the upload triggers the function)"
aws s3 cp lambda/demo_fleet.csv s3://$B/input/demo_fleet.csv --only-show-errors
for i in $(seq 1 30); do
  aws s3 cp s3://$B/results/alerts/demo_fleet-alerts.json /tmp/alerts.json --only-show-errors 2>/dev/null && break; sleep 5
done
python3 -c "
import json;r=json.load(open('/tmp/alerts.json'))
print('drives scored:',r['drives_scored'],' at risk:',r['drives_at_risk'],' seconds:',r['seconds'])
for d in r['at_risk']: print('  ',d['serial_number'],d['failure_probability'],'served by',d['served_by'])" 2>/dev/null || echo "alerts not ready yet - check s3://$B/results/alerts/ and the Lambda logs"

say "6/6 Done"
echo "API (load balancer):   $URL"
echo "CloudWatch dashboard:  $DASH"
echo "Bucket:                $B"
echo "Load test:             python3 ~/cs489/tools/loadtest.py $URL 10"
echo "Delete everything:     bash ~/cs489/tools/cleanup.sh"
