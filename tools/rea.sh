#!/usr/bin/env sh
# REA (Reverse Engineer Anything) launcher for the MoI reverse sessions.
#
# Three things had to be pinned before the Ghidra provider would run here:
#   1. Node >= 22.23.4 (WorkBuddy's bundled 22.22.2 is refused by REA 6.9)
#   2. a 64-bit full JDK 25+ -- JDK 21 is rejected as unsupported_version even
#      though `rea doctor` reports ghidra healthy with it
#   3. ASCII-only paths.  Ghidra is installed under D:\工具, and its Java side
#      decodes that as mojibake ("Error parsing jar:file:/D:/????/ghidra/..."),
#      so the install and the JDK are reached through junctions under D:\rea.
#      Any new path handed to REA must be ASCII too -- copy the binary out of a
#      Chinese-named directory first if it is not.  REA's own tree counts: it
#      writes its Ghidra bridge into <pkg>/bridge/ghidra and Ghidra refuses to
#      load a script from a Chinese path, so the package is mirrored to
#      D://rea//rea-cli (200 MB).
#   4. that npm install ships without bridge/ghidra/*.java; the 11 sources are
#      copied in from the matching 6.9.0 source tree.  Without them Ghidra
#      reports "Invalid script" and every analysis dies as execution_failure.
#
# Usage: tools/rea.sh <rea subcommand> [args...]
set -e

REA_NODE="D:/工具/node/node-v22.23.5-win-x64/node.exe"
REA_CLI="D:/rea/rea-cli/node_modules/rea-agents/scripts/rea.mjs"

GHIDRA_INSTALL_DIR="D:\\rea\\ghidra"
JAVA_HOME="D:\\rea\\jdk25"
export GHIDRA_INSTALL_DIR JAVA_HOME

exec "$REA_NODE" "$REA_CLI" "$@"
