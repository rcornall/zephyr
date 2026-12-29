if(BOARD MATCHES "^(nrf52dk|nrf52840dk)(/|$)")
  set(BOARD_FLASH_RUNNER openocd CACHE STRING "Flash runner")
  set(BOARD_DEBUG_RUNNER openocd CACHE STRING "Debug runner")
endif()
