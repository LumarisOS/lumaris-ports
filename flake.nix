{
  description = "Lumaris Ports cross builds and IPS staging";

  inputs.nixpkgs.url = "tarball+https://codeload.github.com/NixOS/nixpkgs/tar.gz/1a679097240bd2402722c2ee3340320ee9b770c5";
  inputs.sdk = { url = "path:./toolchains/unconfigured"; flake = false; };

  outputs = { nixpkgs, sdk, ... }:
    let
      system = "x86_64-linux";
      pkgs = import nixpkgs { inherit system; };
      configured = builtins.pathExists (sdk + "/sdk.json");
      ports = import ./default.nix { inherit pkgs sdk; };
      unavailable = { base-system = pkgs.runCommand "lumaris-sdk-not-configured" { } ''
        echo 'Supply --override-input sdk path:/absolute/sdk (see README.md).' >&2
        exit 1
      ''; };
      cross = if configured then ports else unavailable;
      fixture = import ./tests/linux.nix { inherit pkgs; };
    in {
      legacyPackages.${system}.cross.x86_64 = cross;
      packages.${system} = cross // { default = cross.base-system; };
      checks.${system} = { linux-fixture = fixture; };
    };
}
