{ pkgs, sdk }:
let
  profile = import ./toolchains/x86_64.nix;
  configFile = sdk + "/sdk.json";
  config = if builtins.pathExists configFile then builtins.fromJSON (builtins.readFile configFile)
    else throw "Lumaris SDK missing. Supply --override-input sdk path:/absolute/sdk (see README.md).";
in import ./lib/package-set.nix { inherit pkgs sdk config profile; }
