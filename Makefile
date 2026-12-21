.PHONY: dev up lab down logs seed eval replay

# Session 1 switches dev to Docker Compose with hot reload.
dev:
	npm run dev

seed:
	npm run seed

# Placeholders: fail loudly so nobody mistakes them for working targets.
up lab down logs:
	@echo "make $@: not implemented yet (Session 1, see docs/PROGRESS.md)" && exit 1

replay:
	@echo "make $@: not implemented yet (Session 9, see docs/PROGRESS.md)" && exit 1

eval:
	@echo "make $@: not implemented yet (Session 10, see docs/PROGRESS.md)" && exit 1
