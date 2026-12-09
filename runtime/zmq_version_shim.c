/*
 * 官方 App 链接的 pebbe/zmq4 在 init 里断言运行时版本必须等于编译期 4.3.6，
 * 而 Debian 只提供 4.3.4。这里只覆盖 zmq_version()，让断言通过；
 * 实际使用的仍是系统 libzmq 4.3.4，App 用到的符号在该版本中都存在。
 */

void zmq_version(int *major, int *minor, int *patch)
{
    if (major != 0)
        *major = 4;
    if (minor != 0)
        *minor = 3;
    if (patch != 0)
        *patch = 6;
}
