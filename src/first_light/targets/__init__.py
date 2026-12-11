"""多个目标平台：同一个引脚表，生成不同平台的工程。

目前：
  stm32  → src/first_light/project.py（HAL，已上板实测）
  esp32  → targets/esp_idf.py（ESP-IDF，见文件头的差异说明）
"""
from . import esp_idf      # noqa: F401
