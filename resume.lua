-- 다른 파일로 넘어가거나(끌어다 놓기 포함) 끌 때 재생 위치 저장. 끝까지 본 파일은 기록 삭제
mp.add_hook('on_unload', 50, function()
    mp.command(mp.get_property_native('eof-reached') and 'delete-watch-later-config' or 'write-watch-later-config')
end)
