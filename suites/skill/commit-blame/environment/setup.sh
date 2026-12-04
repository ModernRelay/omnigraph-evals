printf '%s\n' \
  'query set_level($slug: String, $level: I32) { update Person set { level: $level } where slug = $slug }' \
  'query set_name($slug: String, $name: String) { update Person set { name: $name } where slug = $slug }' > ../setup.gq
m() { omnigraph mutate "$1" --query ../setup.gq --params "$2" --target ./graph.omni --as "$3"; }
m set_level '{"slug":"erin","level":4}' act-omar
m set_level '{"slug":"bob","level":3}' act-priya
m set_name '{"slug":"bob","name":"Robert"}' act-lena
m set_level '{"slug":"alice","level":5}' act-omar
rm ../setup.gq
