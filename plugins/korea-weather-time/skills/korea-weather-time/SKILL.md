---
name: korea-weather-time
description: 한국 날씨와 예보, 시간대 변환을 물을 때 korea-weather-time MCP 도구를 고르는 법입니다.
---

# 한국 날씨와 시간

- 지금 날씨는 `get_current_weather`, 앞으로 6시간은 `get_hourly_forecast`, 강수확률과 최저·최고 기온은 `get_daily_forecast` 로 봅니다.
- "내일", "이따가" 같은 말은 먼저 `get_current_time` 으로 오늘 날짜를 확인한 뒤 풉니다.
- 날씨 도구에는 환경 변수 `KMA_SERVICE_KEY` 가 있어야 합니다. 공공데이터포털의 기상청 단기예보 조회서비스에서 받은 일반 인증키(Decoding)를 씁니다.
- 키가 없어서 실패하면 날씨를 지어내지 말고 키가 필요하다고 알립니다. 시간 도구는 키 없이도 됩니다.
