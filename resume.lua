-- 다른 파일로 넘어가거나(끌어다 놓기 포함) 끌 때 재생 위치 저장. 끝까지 본 파일은 기록 삭제.
-- 라이브(이 PC 안의 임시 주소)는 다시 열면 주소가 달라져 쓸 수 없는 기록이라 남기지 않음
mp.add_hook('on_unload', 50, function()
    local keep = not mp.get_property_native('eof-reached') and not mp.get_property('path', ''):find('^http://127%.0%.0%.1:')
    mp.command(keep and 'write-watch-later-config' or 'delete-watch-later-config')
end)
