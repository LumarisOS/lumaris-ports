{ pkgs, sdk, config, profile }:
let
  lib = pkgs.lib;
  tools = with pkgs; [ bash coreutils diffutils findutils gawk gnugrep gnused gnutar gzip xz gnumake patch binutils-unwrapped python3 pkgconf-unwrapped ];
  mkBuild = attrs: builtins.derivation ({
    system = profile.buildSystem;
    builder = "${pkgs.bash}/bin/bash";
    PATH = lib.makeBinPath tools;
    inherit sdk;
    settings = pkgs.writeText "sdk-settings.json" (builtins.toJSON { inherit config profile; });
    buildLib = ../scripts/build_support.py;
    buildTriplet = pkgs.stdenv.buildPlatform.config;
    nativeCC = "${pkgs.stdenv.cc}/bin/cc";
  } // attrs);
  sdk-check = mkBuild {
    name = "lumaris-sdk-check";
    args = [ "${../builders}/build.sh" "sdk" ];
  };
  mkPackage = recipe:
    let spec = removeAttrs recipe [ "source" "buildInputs" ] // {
      patches = map (patch: "${patch}") (recipe.patches or [ ]);
    };
    in mkBuild {
      name = "lumaris-${recipe.name}-${recipe.version}";
      args = [ "${../builders}/build.sh" "package" ];
      inherit (recipe) source;
      inherit sdk-check;
      recipeFile = pkgs.writeText "${recipe.name}.json" (builtins.toJSON spec);
      dependencies = builtins.toJSON (map toString (recipe.buildInputs or [ ]));
    };
  call = file: extra: mkPackage (import file ({ inherit (pkgs) fetchurl; inherit profile; } // extra));
  packages = {
    hello = call ../pkgs/hello.nix { };
    zlib = call ../pkgs/zlib.nix { };
    xz = call ../pkgs/xz.nix { };
    zlib-consumer = call ../tests/consumer/package.nix { inherit (packages) zlib; };
  };
in packages // {
  inherit sdk-check;
  base-system = pkgs.runCommand "lumaris-base-system" {
    packages = builtins.toJSON (lib.mapAttrs (_: toString) (removeAttrs packages [ "zlib-consumer" ]));
    nativeBuildInputs = [ pkgs.python3 ];
  } ''
    python3 ${../scripts/build_support.py} bundle "$packages" "$out"
  '';
}
