#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <emmintrin.h>
#include <stdint.h>
#include <windows.h>
#include <tlhelp32.h>

typedef struct {
    void* baseAddress;
    size_t regionSize;
} MemoryRegion;

MemoryRegion* get_memory_regions(const char* process_name, int* count) {
    MemoryRegion* memoryRegions = NULL;
    *count = 0;

    DWORD processID = 0;
    HANDLE snapshot = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
    if (snapshot == INVALID_HANDLE_VALUE) {
        fprintf(stderr, "Failed to create snapshot\n");
        return NULL;
    }

    PROCESSENTRY32 processEntry = { 0 };
    processEntry.dwSize = sizeof(PROCESSENTRY32);

    if (Process32First(snapshot, &processEntry)) {
        do {
            if (strcmp(process_name, processEntry.szExeFile) == 0) {
                processID = processEntry.th32ProcessID;
                break;
            }
        } while (Process32Next(snapshot, &processEntry));
    }
    CloseHandle(snapshot);

    if (processID == 0) {
        fprintf(stderr, "Process not found\n");
        return NULL;
    }

    HANDLE hProcess = OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, FALSE, processID);
    if (!hProcess) {
        fprintf(stderr, "Failed to open process\n");
        return NULL;
    }

    MEMORY_BASIC_INFORMATION mbi;
    unsigned char* addr = NULL;

    while (VirtualQueryEx(hProcess, addr, &mbi, sizeof(mbi)) == sizeof(mbi)) {
        if (mbi.State == MEM_COMMIT && !(mbi.Protect & PAGE_NOACCESS)) {
            MemoryRegion* temp = realloc(memoryRegions, (*count + 1) * sizeof(MemoryRegion));
            if (temp == NULL) {
                fprintf(stderr, "Memory allocation failed\n");
                free(memoryRegions);
                CloseHandle(hProcess);
                return NULL;
            }
            memoryRegions = temp;
            memoryRegions[*count].baseAddress = mbi.BaseAddress;
            memoryRegions[*count].regionSize = mbi.RegionSize;
            (*count)++;
        }
        addr += mbi.RegionSize;
    }

    CloseHandle(hProcess);
    return memoryRegions;
}

static PyObject* get_regions(PyObject* self, PyObject* args) {
    const char* process_name;
    unsigned long long region_size;

    if (!PyArg_ParseTuple(args, "sK", &process_name, &region_size)) {
        return NULL;
    }

    int count = 0;
    MemoryRegion* regions = get_memory_regions(process_name, &count);

    for (int i = 0; i < count; i++) {
        if (regions[i].regionSize == region_size) {
            void* baseAddress = regions[i].baseAddress;
            free(regions);
            return PyLong_FromVoidPtr(baseAddress);
        }
    }

    free(regions);
    Py_RETURN_NONE;
}

static PyMethodDef MyMethods[] = {
    {"get_regions", get_regions, METH_VARARGS, "Get memory region base address."},
    {NULL, NULL, 0, NULL}
};

static struct PyModuleDef scanmodule = {
    PyModuleDef_HEAD_INIT,
    "scanmodule",
    NULL,
    -1,
    MyMethods
};

PyMODINIT_FUNC PyInit_scanmodule(void) {
    return PyModule_Create(&scanmodule);
}
