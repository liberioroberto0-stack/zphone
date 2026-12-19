CC ?= gcc
CFLAGS ?= -O2 -Wall -Wextra -fPIC -std=c11
LDFLAGS ?= -shared -Wl,--as-needed
LIBS = -llinphone -lmediastreamer -lbctoolbox -lortp -lpthread

TARGET = libzphone_engine.so
SRC = zphone_engine.c

all: $(TARGET)

$(TARGET): $(SRC) zphone_engine.h
	$(CC) $(CFLAGS) $(EXTRA_CFLAGS) $(LDFLAGS) -o $(TARGET) $(SRC) $(LIBS)

clean:
	rm -f $(TARGET) *.o

.PHONY: all clean
