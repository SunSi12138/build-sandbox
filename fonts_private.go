//go:build localfonts

package main

import "embed"

//go:embed fonts/FZXiaoBiaoSong-B05S.ttf fonts/simhei.ttf fonts/simfang.ttf fonts/times.ttf
var builtins embed.FS

func fontBytes(name string) ([]byte, error) { return builtins.ReadFile("fonts/" + name) }
