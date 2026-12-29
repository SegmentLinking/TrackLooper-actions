# Sourced by cmssw/run.sh and hlt/run.sh after the CMSSW area is set up (needs CMSSW_BASE and SCRAM_ARCH).
#
# setup_data_prs "<spec>,<spec>,..."   with <spec> = [owner/]Subsystem-Package#N (owner defaults to cms-data)
#
# Checks out the head of each data PR into $CMSSW_BASE/external/$SCRAM_ARCH/data/Subsystem/Package/data, which is on
# CMSSW_SEARCH_PATH after $CMSSW_BASE/src and before the release, so the PR's files are found before the release's copy
# of the data package (files that the PR does not have still come from the release). At most one PR per data package:
# the PR head should come with all the files needed (e.g. based on the cms-data version in the release, or a bundle).
# Each call first removes what the previous call installed, so an empty list removes all of them.

DATA_PRS_INSTALLED=()

setup_data_prs() {
  local list spec owner repo pr dest d
  local specs=()
  for d in "${DATA_PRS_INSTALLED[@]}"; do
    rm -rf "$d"
  done
  DATA_PRS_INSTALLED=()
  list=$(echo "$1" | tr -d '[:space:]')
  [[ -z "$list" ]] && return 0
  IFS=',' read -ra specs <<< "$list"
  for spec in "${specs[@]}"; do
    if [[ ! "$spec" =~ ^(([A-Za-z0-9_.-]+)/)?([A-Za-z0-9_.]+-[A-Za-z0-9_.-]+)#([0-9]+)$ ]]; then
      echo "Error: data PR '$spec' is not of the form [owner/]Subsystem-Package#N" >&2
      return 1
    fi
    owner=${BASH_REMATCH[2]:-cms-data}
    repo=${BASH_REMATCH[3]}
    pr=${BASH_REMATCH[4]}
    dest=$CMSSW_BASE/external/$SCRAM_ARCH/data/${repo/-//}/data
    if [[ -e "$dest" ]]; then
      echo "Error: more than one data PR for $repo (or $dest exists already)" >&2
      return 1
    fi
    mkdir -p "$dest"
    DATA_PRS_INSTALLED+=("$dest")
    git -C "$dest" init --quiet
    git -C "$dest" fetch --quiet --depth 1 "https://github.com/$owner/$repo.git" "refs/pull/$pr/head" || return 1
    git -C "$dest" checkout --quiet FETCH_HEAD || return 1
    echo "Data PR $owner/$repo#$pr ($(git -C "$dest" rev-parse --short FETCH_HEAD)) -> $dest"
    rm -rf "$dest/.git"
  done
}
