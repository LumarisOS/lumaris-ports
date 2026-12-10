{ fetchurl, profile }:
{
  name = "xz";
  version = "5.8.4";
  fmri = "compress/xz";
  summary = "XZ compression tools and liblzma";
  inherit (profile) hostTriplet libDir;
  backend = "autotools";
  source = fetchurl {
    urls = [
      "https://distfiles.macports.org/xz/xz-5.8.4.tar.xz"
      "https://github.com/tukaani-project/xz/releases/download/v5.8.4/xz-5.8.4.tar.xz"
    ];
    sha256 = "4ce24038fd4221e0d13bc1a2de7a4db56e90b92b3bf75321f6c14be73f65de4b";
  };
  configureFlags = [ "--disable-nls" "--disable-rpath" "--disable-static" "--disable-scripts" "--disable-doc" ];
  licenses = [ "COPYING" "COPYING.0BSD" "COPYING.GPLv2" "COPYING.GPLv3" "COPYING.LGPLv2.1" ];
  required = [ "usr/bin/xz" "${profile.libDir}/liblzma.so.5" ];
}
