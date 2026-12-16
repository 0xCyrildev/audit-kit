package config

import "testing"

func BenchmarkRedactCleanURL(b *testing.B) {
	dsn := "postgres://<URLCREDENTIALS:1>@127.0.0.1:5432/artex?sslmode=disable"
	b.ReportAllocs()
	b.ResetTimer()
	for b.Loop() {
		if got := Redact(dsn); got == "" {
			b.Fatal("empty")
		}
	}
}

func BenchmarkRedactTokenQuery(b *testing.B) {
	dsn := "postgres://<URLCREDENTIALS:1>@127.0.0.1:5432/artex?sslmode=disable&token=<KV:1>"
	b.ReportAllocs()
	b.ResetTimer()
	for b.Loop() {
		if got := Redact(dsn); got == "" {
			b.Fatal("empty")
		}
	}
}

func BenchmarkRedactLibpq(b *testing.B) {
	dsn := "host=127.0.0.1 port=5432 user=artex password=<KV:2> dbname=artex sslmode=disable"
	b.ReportAllocs()
	b.ResetTimer()
	for b.Loop() {
		if got := Redact(dsn); got == "" {
			b.Fatal("empty")
		}
	}
}
