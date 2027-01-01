/* BB_THREAD_PRIORITY (src/runtime_thread.c): the job workers the game marks lower run lower on the host, the others
 * are left alone, and a thread that has ended is never touched. */
#include "../src/runtime_thread.c"
#include <assert.h>

void runtime_kernel_thread_exit(void) {}
void runtime_thread_keys_cleanup(void) {}
void *runtime_low_map(size_t size,int prot) {
    void *p=mmap(NULL,size,prot,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
    return p==MAP_FAILED ? NULL : p;
}
static pthread_barrier_t started, finish;
static int seen;
static ABI void *body(void *unused) {
    (void)unused;
    pthread_barrier_wait(&started);
    pthread_barrier_wait(&finish);
    seen=getpriority(PRIO_PROCESS,own_host_id());
    return NULL;
}
/* The nice value a thread of `prio` ends with, after its priority became `later`. */
static int nice_of(int prio,int later) {
    ThreadAttr *attr=NULL; GuestThread *t=NULL; void *result;
    assert(!attr_init(&attr) && !attr_set_param(&attr,&prio));
    assert(!thread_create(&t,&attr,body,NULL,"JQ Worker"));
    pthread_barrier_wait(&started);
    if (later!=prio) assert(!thread_set_prio(t,later));
    pthread_barrier_wait(&finish);
    assert(!thread_join(t,&result) && !t->host_id);
    assert(!thread_set_prio(t,767)); /* ended: only noted */
    int noted; assert(!thread_get_prio(t,&noted) && noted==767);
    assert(!attr_destroy(&attr));
    return seen;
}
int main(void) {
    const int on=getenv("BB_THREAD_PRIORITY")!=NULL, base=getpriority(PRIO_PROCESS,0);
    pthread_barrier_init(&started,NULL,2); pthread_barrier_init(&finish,NULL,2);
    assert(nice_of(700,700)==base);
    assert(nice_of(767,767)==base+4*on);
    assert(nice_of(700,767)==base+4*on);
    const int raised=nice_of(478,478); /* the system may refuse to raise it */
    assert(raised==base || (on && raised==base-4));
    printf("thread priority test (%s): OK, 478 runs at nice %d\n",on ? "on" : "off",raised-base);
    return 0;
}
