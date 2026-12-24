mkdir -p /etc/borgmatic.d
for target in local offsite; do
  repository="BORGMATIC_REPOSITORY_${target^^}"
  if [ -n "${!repository}" ]; then
    cat > "/etc/borgmatic.d/$target.yaml" <<YAML
<<: !include /etc/borgmatic/config.yaml

repositories: !retain
  - path: \${$repository}
    label: $target
YAML
  fi
done
