// Copyright 2021, 2024, 2026 by Jon Dart. All Rights Reserved.
//
#include "input.h"
#include "globals.h"

#include <cstdio>
#include <iostream>

extern "C" {
#ifdef _WIN32
#include <windows.h>
#include <io.h>
#else
#include <unistd.h>
#include <sys/resource.h>
#include <sys/select.h>
#endif
};

static void processCmdChars(const char *data, unsigned len, std::string &partial,
                            std::vector<std::string> &cmds, std::mutex &mtx) {
    // parse into command lines; an incomplete last line is kept in partial
    for (unsigned i = 0; i < len; ++i) {
        const char c = data[i];
        if (c == '\r' || c == '\n') {
            if (partial.length()) {
                std::unique_lock<std::mutex> lock(mtx);
                cmds.push_back(partial);
                partial.clear();
            }
        } else {
            partial += c;
        }
    }
}

Input::Input()
{
}

bool Input::checkInput(std::vector<std::string> &cmds, std::mutex &mtx) {
#ifdef _WIN32
    DWORD nchar;
    if (PeekNamedPipe(GetStdHandle(STD_INPUT_HANDLE), NULL, 0,
                      NULL, &nchar, NULL)) {
         unsigned n = 0;
         for (; n < nchar && n < BUF_SIZE; n++) {
            buf[n] = getc(stdin);
         }
         // parse into commands:
         processCmdChars(buf, n, partial, cmds, mtx);
         return true;
    } else {
        return false;
    }
#else
    fd_set readfds;
    struct timeval tv;
    int data;

    FD_ZERO(&readfds);
    FD_SET(STDIN_FILENO, &readfds);
    // set a timeout so it does not block with no input.
    tv.tv_sec=0;
    tv.tv_usec=500;
    int ret = select(16, &readfds, 0, 0, &tv);
    if (ret == 0) {
        // no data available
        return false;
    }
    else if (ret == -1) {
        perror("select");
        return false;
    }
    data=FD_ISSET(STDIN_FILENO, &readfds);
    if (data>0) {
        // we have something to read
        int bytes = read(STDIN_FILENO, buf, BUF_SIZE);
        if (bytes == -1) {
            perror("input poll: read");
            return false;
        }
        else if (bytes) {
            // parse into commands:
            processCmdChars(buf, bytes, partial, cmds, mtx);
            return true;
        }
    }
    return false;
#endif
}

bool Input::readInput(std::vector<std::string> &cmds, std::mutex &mtx)
{
#ifdef _WIN32
    BOOL bSuccess;
    DWORD dwRead;
    if (_isatty(_fileno(stdin))) {
        HANDLE hStdin = GetStdHandle(STD_INPUT_HANDLE);
        // we are reading direct from the console, enable echo & control-char
        // processing
        if (!SetConsoleMode(hStdin, ENABLE_ECHO_INPUT | ENABLE_LINE_INPUT |
                            ENABLE_MOUSE_INPUT | ENABLE_PROCESSED_INPUT)) {
            std::cerr << "SetConsoleMode failed" << std::endl;
        }
        bSuccess = ReadConsole(hStdin, buf, BUF_SIZE, &dwRead, NULL);
        if (bSuccess) {
            processCmdChars(buf, dwRead, partial, cmds, mtx);
            return true;
        }
        else {
            return false;
        }
    }
#endif
    // Linux/Mac or non-console Windows code
    std::string cmd;
    if (std::getline(std::cin, cmd)) {
        // prepend any incomplete line left by checkInput
        if (partial.length()) {
            cmd.insert(0, partial);
            partial.clear();
        }
        if (cmd.length()) {
            std::unique_lock<std::mutex> lock(mtx);
            cmds.push_back(cmd);
        }
        return true;
    } else {
        return false;
    }
}

