printf '%s\n' '{"edge":"WorksOn","from":"grace","to":"p-engine","data":{"hours":8}}' \
  '{"edge":"WorksOn","from":"frank","to":"p-ingest","data":{"hours":6}}' > ../setup.jsonl
omnigraph load --data ../setup.jsonl --mode append --target ./graph.omni
rm ../setup.jsonl
