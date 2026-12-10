{ pkgs }:
let
  profile = (import ../toolchains/x86_64.nix) // {
    fixture = true;
    hostTriplet = pkgs.stdenv.hostPlatform.config;
    ipsArch = "linux-fixture";
    libDir = "/usr/lib";
    elf = { machine = 62; class = 64; endian = "little"; interpreters = [ pkgs.stdenv.cc.bintools.dynamicLinker ]; };
  };
  toolPaths = {
    cc = "${pkgs.stdenv.cc}/bin/gcc";
    cxx = "${pkgs.stdenv.cc}/bin/g++";
  } // builtins.listToAttrs (map (tool: { name = tool; value = "${pkgs.binutils-unwrapped}/bin/${tool}"; })
    [ "ar" "as" "ld" "nm" "ranlib" "strip" ]);
  sdk = pkgs.runCommand "linux-test-sdk" { } (''
    mkdir -p "$out/bin" "$out/sysroot"
  '' + pkgs.lib.concatStringsSep "\n" (pkgs.lib.mapAttrsToList (name: path: ''
    install -m755 ${pkgs.writeShellScript "fixture-${name}" ''exec ${path} "$@"''} "$out/bin/${name}"
  '') toolPaths));
  config = builtins.removeAttrs profile [ "fixture" ] // {
    schemaVersion = 1;
    sdkId = "linux-test-only";
    abiRevision = "linux-test-only";
    sysroot = "sysroot";
    tools = builtins.mapAttrs (name: _: "bin/${name}") toolPaths;
  };
  ports = import ../lib/package-set.nix { inherit pkgs sdk profile config; };
in pkgs.runCommand "lumaris-ports-linux-fixtures" {
  nativeBuildInputs = [ pkgs.python3 ];
} ''
  python3 -B -m unittest discover -s ${../.}/tests -p 'test_*.py' -v
  ${ports.hello}/proto/usr/bin/hello | grep -Fx 'Hello, world!'
  export LD_LIBRARY_PATH=${ports.xz}/proto/usr/lib
  printf 'round trip\n' | ${ports.xz}/proto/usr/bin/xz | ${ports.xz}/proto/usr/bin/xz -d | grep -Fx 'round trip'
  LD_LIBRARY_PATH=${ports.zlib}/proto/usr/lib ${ports.zlib-consumer}/proto/usr/bin/zlib-consumer | grep -Fx '1.4'
  test -f ${ports.base-system}/packages.json
  touch "$out"
''
