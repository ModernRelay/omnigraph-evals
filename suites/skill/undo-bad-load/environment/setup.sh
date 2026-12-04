printf '%s\n' \
  '{"type":"Person","data":{"slug":"alice","name":"Alice","role":"engineer","level":9,"joined":"2021-03-01"}}' \
  '{"type":"Person","data":{"slug":"zed","name":"Zed","role":"designer","joined":"2026-01-01"}}' \
  '{"edge":"WorksOn","from":"zed","to":"p-site","data":{"hours":15}}' > ../setup.jsonl
omnigraph load --data ../setup.jsonl --mode merge --target ./graph.omni --as act-ci
printf '%s\n' 'query set_level($slug: String, $level: I32) { update Person set { level: $level } where slug = $slug }' > ../setup.gq
omnigraph mutate set_level --query ../setup.gq --params '{"slug":"carol","level":4}' --target ./graph.omni --as act-omar
rm ../setup.jsonl ../setup.gq
