{ fetchurl, profile }:
{
  name = "zlib";
  version = "1.4";
  fmri = "library/zlib";
  summary = "zlib compression library";
  inherit (profile) hostTriplet libDir;
  backend = "zlib";
  source = fetchurl {
    url = "https://zlib.net/zlib-1.4.tar.gz";
    sha256 = "02dd159783677a749c04adbdd02b55b8a2bcc7e054f51b76b549199a916ad584";
  };
  patches = [ ./patches/zlib-solaris-host.patch ];
  licenses = [ "LICENSE" ];
  required = [ "usr/include/zlib.h" "${profile.libDir}/libz.so.1" ];
}
