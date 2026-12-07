#!/bin/sh
set -e
eval-prepare
cd /app
omnigraph branch create review/mentoring --target ./graph.omni
printf '%s\n' '{"edge":"Mentors","from":"grace","to":"erin"}' > mentoring.jsonl
omnigraph load --data mentoring.jsonl --mode append --branch review/mentoring --target ./graph.omni
omnigraph branch merge review/mentoring --into main --target ./graph.omni
omnigraph branch delete review/mentoring --target ./graph.omni
