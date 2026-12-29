// A small relocatable Finder entry point. Document data lives outside the app.
#include <mach-o/dyld.h>
#include <unistd.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <limits.h>
#include <libgen.h>
#include <fcntl.h>

int main(int argc,char **argv) {
    char name[PATH_MAX],resolved[PATH_MAX];
    uint32_t n=sizeof(name);
    if (_NSGetExecutablePath(name,&n) || !realpath(name,resolved) ||
        chdir(dirname(resolved)) || chdir("../Resources/Euboulia")) return 1;
    const int test=argc==2&&!strcmp(argv[1],"--no-browser");
    if (!test) {
        // Let Finder relaunch the entry point to reopen the existing session.
        pid_t child=fork();
        if(child<0)return 1;
        if(child>0)return 0;
        if(setsid()<0)return 1;
        int fd=open("/dev/null",O_RDWR);
        if(fd>=0){
            for(int i=0;i<=2;i++)dup2(fd,i);
            if(fd>2)close(fd);
        }
    }
    setenv("SSL_CERT_FILE","/etc/ssl/cert.pem",1);
    const char *py="../python/bin/python3.14";
    execl(py,py,"-I","-B","-X","utf8","launch_mac.py",test?"--no-browser":NULL,(char *)NULL);
    perror("Euboulia");
    return 1;
}
