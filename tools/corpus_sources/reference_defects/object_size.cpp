// clang++ -c object_size.cpp
//
// Android's libc puts `pass_object_size` on the buffers of its fortified functions, and
// Clang writes it after the type of the parameter that has it.

#define SIZE(n) __attribute__((pass_object_size(n)))

void s1(char *const to SIZE(1), unsigned long, const char *, ...) {}
void s2(const char *const from SIZE(0)) {}
template <typename T> void s3(T *const to SIZE(0), const T *const from SIZE(0), T *) {}
void copy(int *p) { s3<int>(p, p, p); }
