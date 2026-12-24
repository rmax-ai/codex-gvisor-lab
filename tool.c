#include <stdio.h>
#include <unistd.h>
#include <sys/resource.h>
#include <string.h>

int main(int argc, char **argv) {
    if (argc != 2) return 1;
    int build = !strcmp(argv[1], "build_fixture");
    struct rlimit lim;
    if (getrlimit(RLIMIT_NOFILE, &lim)) return 2;
    if (build) {
        FILE *f = fopen("/tmp/marker", "w");
        if (!f) return 3;
        fclose(f);
    }
    FILE *f = fopen("/work/result", build ? "w" : "r");
    if (!f) return 4;
    if (build) fputs("X", f);
    else if (fgetc(f) != 'X') return 5;
    if (fclose(f)) return 6;
    f = fopen("/work/write-test", "w");
    printf("{\"write\":%d,\"marker\":%d,\"config\":%d,\"nofile\":%lu}\n",
           !!f, !access("/tmp/marker", R_OK), !access("/agent/config.toml", R_OK),
           (unsigned long)lim.rlim_cur);
    return 0;
}
