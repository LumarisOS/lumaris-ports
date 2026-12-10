all: zlib-consumer

zlib-consumer: main.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $(LDFLAGS) -o $@ $< $$($(PKG_CONFIG) --cflags --libs zlib)

install: zlib-consumer
	install -D -m 0755 zlib-consumer $(DESTDIR)/usr/bin/zlib-consumer
