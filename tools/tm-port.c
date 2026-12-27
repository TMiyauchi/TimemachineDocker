// Only change the port attribute on this Mac's exact Time Machine entry.
// No password data is read or written.
#include <Security/Security.h>
#include <stdio.h>
#include <string.h>
static void check(OSStatus rc) {
    if (rc) { fprintf(stderr, "Keychain error %d\n", (int)rc); exit(1); }
}
#define FIELD(tag, str) {tag, sizeof(str)-1, (void *)(str)}
int main(int argc, char **argv) {
    SecKeychainRef kc = NULL;
    check(SecKeychainOpen("/Library/Keychains/System.keychain", &kc));
    UInt32 protocol = kSecProtocolTypeSMB, port = 0;
    SecKeychainAttribute fields[] = {
        FIELD(kSecServerItemAttr, "127.0.0.1"),
        FIELD(kSecAccountItemAttr, "tmbackup"),
        FIELD(kSecPathItemAttr, "/TimeMachine"),
        {kSecProtocolItemAttr, sizeof protocol, &protocol},
        {kSecPortItemAttr, sizeof port, &port}
    };
    SecKeychainAttributeList filter = {5, fields};
    SecKeychainSearchRef search = NULL;
    SecKeychainItemRef item = NULL, extra = NULL;
    check(SecKeychainSearchCreateFromAttributes(kc, kSecInternetPasswordItemClass, &filter, &search));
    check(SecKeychainSearchCopyNext(search, &item));
    if (SecKeychainSearchCopyNext(search, &extra) != errSecItemNotFound) return 2;
    puts("Matched one tmbackup@127.0.0.1/TimeMachine item with port 0.");
    if (argc == 2 && !strcmp(argv[1], "--apply")) {
        port = 1445;
        SecKeychainAttributeList change = {1, &fields[4]};
        check(SecKeychainItemModifyAttributesAndData(item, &change, 0, NULL));
        puts("Updated port to 1445.");
    }
    return 0;
}
