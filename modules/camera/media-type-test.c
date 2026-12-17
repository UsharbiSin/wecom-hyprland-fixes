/* 不打开设备；验证 WoW64 媒体结构转换。 */
#include <stddef.h>
#include <string.h>
#include "v4l.c"

int main(void)
{
    AM_MEDIA_TYPE original;
    struct am_media_type32 converted;
    C_ASSERT(offsetof(struct am_media_type32, pUnk) == 60);
    C_ASSERT(sizeof(struct am_media_type32) == 72);
    memset(&original, 0x12, sizeof(original));
    memset(&converted, 0xa5, sizeof(converted));
    put_media_type(&original, &converted);
    if (converted.pUnk != 0) return 1;
    if (memcmp(&converted.majortype, &original.majortype, sizeof(GUID)))
        return 2;
    if (memcmp(&converted.formattype, &original.formattype, sizeof(GUID)))
        return 3;
    /* 缓冲区地址和长度由外层调用者维护，转换器不能覆盖它们。 */
    if (converted.cbFormat != 0xa5a5a5a5u ||
        converted.pbFormat != 0xa5a5a5a5u) return 4;
    puts("通过：WoW64 pUnk 初始化与调用者缓冲区保留");
    return 0;
}
