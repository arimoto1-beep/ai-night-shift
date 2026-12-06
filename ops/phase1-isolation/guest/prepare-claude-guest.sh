#!/bin/bash
# Run in the approved, dedicated Ubuntu guest only. Default: print a plan.
set -euo pipefail

account=ans-claude
profile=/var/lib/ans-claude
work_mount=/mnt/ans-experiment
work=$work_mount/ans-work

printf '%s\n' "Create locked non-admin account $account on the approved Ubuntu VM." \
  "Protect $profile; create $work only on the mounted, designated work disk."
if [[ $# -eq 0 || ( $# -eq 1 && $1 == --plan ) ]]; then
  exit 0
fi
if [[ $# -ne 3 || $1 != --apply || $2 != --confirm-dedicated-vm || ! $3 =~ ^[[:xdigit:]]{8}(-[[:xdigit:]]{4}){3}-[[:xdigit:]]{12}$ ]]; then
  echo 'Usage: prepare-claude-guest.sh --apply --confirm-dedicated-vm WORK_FILESYSTEM_UUID' >&2
  exit 2
fi
[[ $EUID -eq 0 && -f /etc/os-release && $(systemd-detect-virt --vm) == microsoft ]] || {
  echo 'Requires root inside the approved Hyper-V guest.' >&2; exit 1;
}
grep -qx 'ID=ubuntu' /etc/os-release && grep -qx 'VERSION_ID="24.04"' /etc/os-release || {
  echo 'Expected Ubuntu 24.04.' >&2; exit 1;
}
expected_uuid=${3,,}
[[ ! -L $work_mount && $(realpath -e -- "$work_mount") == "$work_mount" &&
   $(findmnt -nr -M "$work_mount" -o UUID,FSTYPE) == "$expected_uuid ext4" &&
   $(findmnt -nr -M / -o UUID) != "$expected_uuid" && $(stat -c '%u' "$work_mount") == 0 ]] || {
  echo 'The dedicated root-owned ext4 work mount and its UUID could not be confirmed.' >&2; exit 1;
}
mount_mode=$(stat -c '%a' "$work_mount")
if (( (8#$mount_mode & 022) != 0 )); then
  echo 'The work mount root must not be writable by the group or other users.' >&2
  exit 1
fi
if getent passwd "$account" >/dev/null || getent group "$account" >/dev/null ||
   [[ -e $profile || -L $profile || -e $work || -L $work ]]; then
  echo 'A name or path already exists. Review partial setup before retrying.' >&2
  exit 1
fi

trap 'logger -t ans-phase1-setup -- "guest preparation failed at line $LINENO"' ERR
logger -t ans-phase1-setup -- 'guest preparation started'
useradd --create-home --home-dir "$profile" --shell /usr/sbin/nologin --user-group "$account"
chmod 0700 -- "$profile"
install -d -o "$account" -g "$account" -m 0700 -- "$work"
[[ $(id -Gn "$account") == "$account" && $(passwd -S "$account" | awk '{print $2}') == L ]] || {
  echo 'The experiment account is not restricted as expected.' >&2; exit 1;
}
logger -t ans-phase1-setup -- 'locked experiment account, private profile and work directory prepared'
printf '%s\n' 'Preparation complete. No Claude Code installation or authentication was performed.'
