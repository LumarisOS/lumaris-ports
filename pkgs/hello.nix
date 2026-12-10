{ fetchurl, profile }:
{
  name = "hello";
  version = "2.12.2";
  fmri = "utility/hello";
  summary = "GNU Hello";
  inherit (profile) hostTriplet libDir;
  backend = "autotools";
  source = fetchurl {
    url = "https://ftp.gnu.org/gnu/hello/hello-2.12.2.tar.gz";
    sha256 = "5a9a996dc292cc24dcf411cee87e92f6aae5b8d13bd9c6819b4c7a9dce0818ab";
  };
  configureFlags = [ "--disable-nls" ];
  licenses = [ "COPYING" ];
  required = [ "usr/bin/hello" ];
}
