"""Pinned expectations for S09.9.1 lexical sources (S09.9.2 strong validation).
Any mismatch is a hard failure, not a warning."""
SOURCES = {
 "beidasinitic": ("lexibank/beidasinitic", "master"),
 "liusinitic": ("lexibank/liusinitic", "master"),
 "houchinese": ("SequenceComparison/houchinese", "main"),
}
FILES = ["cldf/forms.csv", "cldf/languages.csv", "cldf/parameters.csv", "LICENSE", "README.md", "metadata.json"]
EXPECTED = {
 "beidasinitic": {
  "rows": 18059,
  "clean_sha256": "cfabbf4d78ad06b18b707892818f101c3eff12758a63885f7d26ec03c98abdcf",
  "clean_bytes": 7427203,
  "files": {
   "forms.csv": {
    "bytes": 2252433,
    "sha256": "1e7e56677076da4936e2247fc08b5dc905f24030a115b87c0dbdde894481ca68"
   },
   "languages.csv": {
    "bytes": 1915,
    "sha256": "b6410c7d5038605a99576d5efb9ae8285efab4dcef5eac7c3e08f6d4a816bf6c"
   },
   "parameters.csv": {
    "bytes": 44075,
    "sha256": "e08c90929466b1a2f0b8c9af035887719e9c8f2418c70d47a0557f0d4c57d6f9"
   },
   "LICENSE": {
    "bytes": 18652,
    "sha256": "945fbcb37deca05bccd7c3ca0e261679f1f5373515504fdbad68f6f3cf6f49b9"
   },
   "README.md": {
    "bytes": 2707,
    "sha256": "65395db5b3de6ae466ccfacc3c85295d3f866c9e0918c435fe013f1c0396d940"
   },
   "metadata.json": {
    "bytes": 385,
    "sha256": "2a10d1fd9331dab15d712479e57334a3ae6ec547116c1c00695be5e8262995de"
   }
  }
 },
 "liusinitic": {
  "rows": 4302,
  "clean_sha256": "ed80f0096da65f3989ed7ff0ff50107cd8b1f68ced2c646dce4603bf63358d27",
  "clean_bytes": 1635141,
  "files": {
   "forms.csv": {
    "bytes": 567187,
    "sha256": "7496caf7dd62373791d700c0eb05e154ed7f8d7f9c8a41fb5a9b060a07c70fca"
   },
   "languages.csv": {
    "bytes": 2333,
    "sha256": "4e796ba750c9e93e86c2398a8bc4199b6501888b181276ca2c46de13575ccec0"
   },
   "parameters.csv": {
    "bytes": 6292,
    "sha256": "6ea8a355d2dec1090010b6c2f77e806bf73b6231061be7dcf693721e8cf3d11d"
   },
   "LICENSE": {
    "bytes": 18652,
    "sha256": "945fbcb37deca05bccd7c3ca0e261679f1f5373515504fdbad68f6f3cf6f49b9"
   },
   "README.md": {
    "bytes": 2578,
    "sha256": "f72ae8a62b460ab29c65407130dc04f8e82ee554600321136fcdbc9c8cd61828"
   },
   "metadata.json": {
    "bytes": 462,
    "sha256": "5bee3a101c177a54aec933c80b9bc6a1b7910806c90349c03fa8924239d96965"
   }
  }
 },
 "houchinese": {
  "rows": 2789,
  "clean_sha256": "9319b1dc050e438b84883941375b98776c22f492d27fe5891220cbce07ffc71d",
  "clean_bytes": 1103429,
  "files": {
   "forms.csv": {
    "bytes": 381075,
    "sha256": "e87436fd1de60ff85faca41d833ca0f50ef570719507b02434717c2d27cc1f5a"
   },
   "languages.csv": {
    "bytes": 1269,
    "sha256": "54dcbfb9827e38c7892232b27d7f559ac0ad17cb6f3294dc963325d360ca9492"
   },
   "parameters.csv": {
    "bytes": 4722,
    "sha256": "f4b9d55f228ceff48e83e67001a777256abc6b12beed1bfb8315a03cc962d02c"
   },
   "LICENSE": {
    "bytes": 18652,
    "sha256": "945fbcb37deca05bccd7c3ca0e261679f1f5373515504fdbad68f6f3cf6f49b9"
   },
   "README.md": {
    "bytes": 2370,
    "sha256": "029b2fe59bcf52f838cd09496686089b8f68baf7311292616bafc86bbd44c3f6"
   },
   "metadata.json": {
    "bytes": 346,
    "sha256": "398d09e3c4f0cab6fbe27f40df524e8575d9b6acaa8d686c94422e30b5762547"
   }
  }
 }
}
EXPECTED_TOTAL = 25150
# exact duplicate (language_id, parameter_id, form, segments) keys across all sources
EXPECTED_EXACT_DUP_KEYS = 2
# (language_id, parameter_id) keys carrying >1 distinct (form, segments) variant reading
EXPECTED_VARIANT_KEYS = {"beidasinitic": 1675, "liusinitic": 371, "houchinese": 580}
EXPECTED_LANGUAGES = {"beidasinitic": 18, "liusinitic": 19, "houchinese": 15}
