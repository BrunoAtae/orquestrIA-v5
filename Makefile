# Atalhos do MODO DEMO (o mesmo que ./demo.sh). Ver docs/DEMO.md.
.PHONY: demo demo-subir demo-roteiro demo-logs demo-parar demo-limpar

demo:
	./demo.sh

demo-subir:
	./demo.sh subir

demo-roteiro:
	./demo.sh roteiro

demo-logs:
	./demo.sh logs

demo-parar:
	./demo.sh parar

demo-limpar:
	./demo.sh limpar
