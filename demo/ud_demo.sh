#!/bin/bash
# EC2 user-data: install and start the prediction API (gunicorn on port 80) and the CloudWatch agent.
export HOME=/root
B=__BUCKET__
exec > >(tee -a /var/log/dfp-setup.log) 2>&1
echo "== $(date -u) setup start"
dnf install -y python3-pip amazon-cloudwatch-agent >/dev/null
mkdir -p /opt/dfp-api /var/log/dfp-api && cd /opt/dfp-api
aws s3 cp s3://$B/demo/demo_bundle.tgz . && tar xzf demo_bundle.tgz
pip3 install -q -r requirements-demo.txt
cat > /etc/systemd/system/dfp-api.service <<'UNIT'
[Unit]
Description=CS489 disk failure prediction API
After=network-online.target
[Service]
WorkingDirectory=/opt/dfp-api
ExecStart=/usr/local/bin/gunicorn -w 2 -b 0.0.0.0:80 --access-logfile /var/log/dfp-api/access.log --error-logfile /var/log/dfp-api/app.log --log-level info app:app
Restart=always
[Install]
WantedBy=multi-user.target
UNIT
[ -x /usr/local/bin/gunicorn ] || sed -i 's#/usr/local/bin/gunicorn#/usr/bin/env gunicorn#' /etc/systemd/system/dfp-api.service
systemctl daemon-reload && systemctl enable --now dfp-api
cat > /opt/aws/amazon-cloudwatch-agent/etc/cw.json <<'CW'
{"logs":{"logs_collected":{"files":{"collect_list":[
 {"file_path":"/var/log/dfp-api/access.log","log_group_name":"/cs489/dfp-api","log_stream_name":"{instance_id}-access"},
 {"file_path":"/var/log/dfp-api/app.log","log_group_name":"/cs489/dfp-api","log_stream_name":"{instance_id}-app"},
 {"file_path":"/var/log/dfp-setup.log","log_group_name":"/cs489/dfp-api","log_stream_name":"{instance_id}-setup"}]}}},
 "metrics":{"namespace":"CS489/DFP","metrics_collected":{"mem":{"measurement":["mem_used_percent"]},"disk":{"measurement":["used_percent"],"resources":["/"]}}}}
CW
/opt/aws/amazon-cloudwatch-agent/bin/amazon-cloudwatch-agent-ctl -a fetch-config -m ec2 -s -c file:/opt/aws/amazon-cloudwatch-agent/etc/cw.json || echo "CloudWatch agent not started"
sleep 3; curl -s localhost/health; echo
echo "== $(date -u) setup done"
aws s3 cp /var/log/dfp-setup.log s3://$B/logs/setup.log --only-show-errors
