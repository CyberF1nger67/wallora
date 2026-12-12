# FindLZ4
# -------
#
# Finds the LZ4 compression library (liblz4) and its header.
#
# Input variables:
#   LZ4_ROOT          - optional prefix to search first (passed to find_path/find_library)
#
# Result variables:
#   LZ4_FOUND         - TRUE if lz4.h and liblz4 were found and the version is 1.7 or newer
#   LZ4_INCLUDE_DIR   - directory that contains lz4.h
#   LZ4_LIBRARY       - the liblz4 library file
#   LZ4_VERSION       - version string, for example 1.9.4
#
# The engine needs LZ4_compress_default(), which appeared in LZ4 1.7.0, and
# LZ4_decompress_safe() for the texture data.

find_path(LZ4_INCLUDE_DIR
  NAMES lz4.h
  HINTS ${LZ4_ROOT}
  PATH_SUFFIXES include)

find_library(LZ4_LIBRARY
  NAMES lz4
  HINTS ${LZ4_ROOT}
  PATH_SUFFIXES lib lib64)

set(LZ4_VERSION_OK FALSE)
if(LZ4_INCLUDE_DIR AND EXISTS "${LZ4_INCLUDE_DIR}/lz4.h")
  file(READ "${LZ4_INCLUDE_DIR}/lz4.h" _lz4_header)

  string(REGEX MATCH "#define[ \t]+LZ4_VERSION_MAJOR[ \t]+([0-9]+)" _ "${_lz4_header}")
  set(_lz4_major "${CMAKE_MATCH_1}")
  string(REGEX MATCH "#define[ \t]+LZ4_VERSION_MINOR[ \t]+([0-9]+)" _ "${_lz4_header}")
  set(_lz4_minor "${CMAKE_MATCH_1}")
  string(REGEX MATCH "#define[ \t]+LZ4_VERSION_RELEASE[ \t]+([0-9]+)" _ "${_lz4_header}")
  set(_lz4_release "${CMAKE_MATCH_1}")

  if(_lz4_major AND _lz4_minor)
    set(LZ4_VERSION "${_lz4_major}.${_lz4_minor}.${_lz4_release}")
    if(_lz4_major GREATER 1 OR (_lz4_major EQUAL 1 AND _lz4_minor GREATER_EQUAL 7))
      set(LZ4_VERSION_OK TRUE)
    endif()
  endif()
endif()

if(LZ4_VERSION AND NOT LZ4_VERSION_OK)
  set(_lz4_fail_message "liblz4 ${LZ4_VERSION} is too old: LZ4 1.7.0 or newer is required")
else()
  set(_lz4_fail_message "liblz4 was not found: install the lz4 development package (lz4-devel / liblz4-dev)")
endif()

include(FindPackageHandleStandardArgs)
find_package_handle_standard_args(LZ4
  REQUIRED_VARS LZ4_LIBRARY LZ4_INCLUDE_DIR LZ4_VERSION_OK
  VERSION_VAR LZ4_VERSION
  FAIL_MESSAGE "${_lz4_fail_message}")

mark_as_advanced(LZ4_INCLUDE_DIR LZ4_LIBRARY)
