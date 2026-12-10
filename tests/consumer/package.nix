{ fetchurl, profile, zlib }:
{
  name = "zlib-consumer";
  version = "1";
  fmri = "diagnostic/zlib-consumer";
  summary = "Lumaris Ports zlib link check";
  inherit (profile) hostTriplet libDir;
  backend = "make";
  source = ./source;
  buildInputs = [ zlib ];
  licenses = [ "LICENSE" ];
  required = [ "usr/bin/zlib-consumer" ];
  expectedNeeded = [ "libz.so.1" ];
}
