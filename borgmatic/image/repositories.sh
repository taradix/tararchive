mkdir -p /etc/borgmatic.d
for target in local offsite; do
  repository="BORGMATIC_REPOSITORY_${target^^}"
  if [ -n "${!repository}" ]; then
    ln -sf "/etc/taradix/borgmatic/$target.yaml" /etc/borgmatic.d/
  fi
done
