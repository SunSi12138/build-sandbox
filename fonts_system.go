//go:build !localfonts

package main

// A zero-length font tells the renderer to choose an installed font.
func fontBytes(string) ([]byte, error) { return nil, nil }
