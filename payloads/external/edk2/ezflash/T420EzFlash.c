/* T420-only, boot-services-only SPI updater. No lock bypass.
 * The caller must supply a trusted, locally built 3 MiB BIOS region.
 * This is not a signed-capsule implementation.
 */
#include <Uefi.h>
#include <Protocol/SimpleFileSystem.h>
#include <Guid/FileInfo.h>
#include <Guid/FileSystemInfo.h>
#include <Library/UefiLib.h>
#include <Library/UefiBootServicesTableLib.h>
#include <Library/UefiRuntimeServicesTableLib.h>
#include <Library/BaseMemoryLib.h>
#include <Library/MemoryAllocationLib.h>
#include <Library/IoLib.h>
#include <Library/PciLib.h>

#define BIOS_BASE    0x500000U
#define BIOS_SIZE    0x300000U
#define FMAP_OFFSET  0x090000U
#define CODE_OFFSET  0x091000U
#define SECTOR_SIZE  0x1000U
#define LPC(Reg) PCI_LIB_ADDRESS(0, 31, 0, (Reg))
#define HSFS 0x3804U
#define HSFC 0x3806U
#define FADDR 0x3808U
#define FDATA 0x3810U
#define FRAP 0x3850U
#define FREG1 0x3858U
#define PR0 0x3874U

/* Intel 6-series SPI register map, relative to RCBA + 0x3800. */
typedef struct {
  UINT32 Bfpr;
  UINT16 Hsfs, Hsfc;
  UINT32 Faddr, Reserved0, Fdata[16], Frap, Freg[5], Reserved1[3], Pr[5];
} T420_SPI_REGS;
STATIC_ASSERT (0x3800 + OFFSET_OF (T420_SPI_REGS, Hsfs) == HSFS, "HSFS offset");
STATIC_ASSERT (0x3800 + OFFSET_OF (T420_SPI_REGS, Hsfc) == HSFC, "HSFC offset");
STATIC_ASSERT (0x3800 + OFFSET_OF (T420_SPI_REGS, Faddr) == FADDR, "FADDR offset");
STATIC_ASSERT (0x3800 + OFFSET_OF (T420_SPI_REGS, Fdata) == FDATA, "FDATA offset");
STATIC_ASSERT (0x3800 + OFFSET_OF (T420_SPI_REGS, Frap) == FRAP, "FRAP offset");
STATIC_ASSERT (0x3800 + OFFSET_OF (T420_SPI_REGS, Freg) + sizeof (UINT32) == FREG1, "FREG1 offset");
STATIC_ASSERT (0x3800 + OFFSET_OF (T420_SPI_REGS, Pr) == PR0, "PR0 offset");

STATIC UINTN mRcba;
STATIC UINT8 *mImage;
STATIC UINT8 *mOld;
STATIC BOOLEAN mWriteEnabled;
STATIC BOOLEAN mWriteStarted;
STATIC CONST CHAR16 *mDetail=L"Unknown failure";
STATIC UINT64 mDetailValue;
STATIC UINT64 mSourceSize;
STATIC BOOLEAN mShowReadProgress;
STATIC VOID TfReadProgress(UINT32 Offset, UINTN Size);

STATIC UINT16 Le16(CONST UINT8 *P) {
  return (UINT16)(P[0] | (P[1] << 8));
}
STATIC UINT32 Le32(CONST UINT8 *P) {
  return (UINT32)P[0] | ((UINT32)P[1] << 8) |
         ((UINT32)P[2] << 16) | ((UINT32)P[3] << 24);
}
STATIC UINT32 Be32(CONST UINT8 *P) {
  return ((UINT32)P[0] << 24) | ((UINT32)P[1] << 16) |
         ((UINT32)P[2] << 8) | P[3];
}
STATIC EFI_STATUS WaitReady(VOID) {
  UINTN N;
  for (N = 0; N < 3000000; N++) {
    UINT16 S = MmioRead16(mRcba + HSFS);
    if (S == 0xffff) return EFI_DEVICE_ERROR;
    if (!(S & 0x20)) return EFI_SUCCESS;
    gBS->Stall(10);
  }
  return EFI_TIMEOUT;
}

STATIC EFI_STATUS WaitCycle(UINT32 Address) {
  UINTN N;
  for (N = 0; N < 3000000; N++) {
    UINT16 S = MmioRead16(mRcba + HSFS);
    if (S == 0xffff || (!(S & 0x20) && (S & 7))) {
      mDetailValue = ((UINT64)Address << 32) | S;
      return S != 0xffff && (S & 7) == 1 ? EFI_SUCCESS : EFI_DEVICE_ERROR;
    }
    gBS->Stall(10);
  }
  mDetailValue = ((UINT64)Address << 32) | MmioRead16(mRcba + HSFS);
  return EFI_TIMEOUT;
}

/* Hardware sequencing on Intel 6-series. All callers use bounded addresses. */
STATIC EFI_STATUS Cycle(UINT32 Address, UINT16 Kind, UINT8 *Data, UINTN Count) {
  EFI_STATUS Status;
  UINTN I;
  UINT16 C;
  mDetailValue=Address;
  if (Address < BIOS_BASE + (Kind == 0 ? FMAP_OFFSET : CODE_OFFSET) ||
      Address >= BIOS_BASE + BIOS_SIZE ||
      Count == 0 || Count > 64 || Count > BIOS_BASE + BIOS_SIZE - Address)
    return EFI_INVALID_PARAMETER;
  if (Kind != 0 && !mWriteEnabled) return EFI_ACCESS_DENIED;
  if (Kind == 3 && ((Address & (SECTOR_SIZE - 1)) || Count != SECTOR_SIZE / 64))
    return EFI_INVALID_PARAMETER;
  Status = WaitReady();
  if (EFI_ERROR(Status)) return Status;
  MmioWrite16(mRcba + HSFS, 7);
  MmioWrite32(mRcba + FADDR, Address & 0x01ffffffU);
  if (Kind == 2) {
    for (I = 0; I < Count; I += 4) {
      UINT32 V = 0xffffffff;
      UINTN J;
      for (J = 0; J < 4 && I + J < Count; J++)
        V = (V & ~(0xffU << (8 * J))) | ((UINT32)Data[I + J] << (8 * J));
      MmioWrite32(mRcba + FDATA + I, V);
    }
  }
  C = (UINT16)((Kind << 1) | 1 | (Kind == 3 ? 0 : (((Count - 1) & 63) << 8)));
  MmioWrite16(mRcba + HSFC, C);
  Status = WaitCycle(Address);
  if (EFI_ERROR(Status)) return Status;
  if (Kind == 0) {
    for (I = 0; I < Count; I += 4) {
      UINT32 V = MmioRead32(mRcba + FDATA + I);
      UINTN J;
      for (J = 0; J < 4 && I + J < Count; J++)
        Data[I + J] = (UINT8)(V >> (8 * J));
    }
  }
  return EFI_SUCCESS;
}

/* Read an aligned block of the code area. */
STATIC EFI_STATUS ReadCode(UINT32 Offset, UINT8 *Buffer, UINTN Size) {
  UINTN I;
  if (Offset < FMAP_OFFSET || Offset > BIOS_SIZE || Size > BIOS_SIZE - Offset ||
      (Offset & 63) || (Size & 63)) return EFI_INVALID_PARAMETER;
  for (I = 0; I < Size; I += 64) {
    if (mShowReadProgress && (I & 0x1ffff) == 0) TfReadProgress((UINT32)I,Size);
    EFI_STATUS S = Cycle(BIOS_BASE + Offset + (UINT32)I, 0, Buffer + I, 64);
    if (EFI_ERROR(S)) return S;
  }
  return EFI_SUCCESS;
}

STATIC BOOLEAN NameEquals(CONST UINT8 *Field, CONST CHAR8 *Name) {
  UINTN I;
  for (I = 0; I < 32; I++) {
    if (Field[I] != (UINT8)Name[I]) return FALSE;
    if (Name[I] == 0) return TRUE;
  }
  return FALSE;
}
STATIC BOOLEAN ValidFmap(CONST UINT8 *Image) {
  CONST UINT8 *F = Image + FMAP_OFFSET;
  STATIC CONST CHAR8 *Names[] = {"BIOS", "RW_MRC_CACHE", "SMMSTORE", "FMAP", "COREBOOT"};
  STATIC CONST UINT32 Off[] = {0x500000, 0x500000, 0x510000, 0x590000, 0x591000};
  STATIC CONST UINT32 Len[] = {0x300000, 0x10000, 0x80000, 0x1000, 0x26f000};
  UINTN I, J;
  UINT32 Seen = 0;
  if (CompareMem(F, "__FMAP__", 8) || F[8] != 1 ||
      Le32(F + 10) != 0 || Le32(F + 14) != 0 ||
      Le32(F + 18) != 0x800000 || Le16(F + 54) != 5) return FALSE;
  for (I = 0; I < 5; I++) {
    CONST UINT8 *A = F + 56 + I * 42;
    for (J = 0; J < 5; J++) {
      if (NameEquals(A + 8, Names[J]) && Le32(A) == Off[J] && Le32(A + 4) == Len[J]) {
        if (Seen & (1U << J)) return FALSE;
        Seen |= 1U << J;
        break;
      }
    }
    if (J == 5) return FALSE;
  }
  return Seen == 31;
}

STATIC BOOLEAN HasBoardId(CONST UINT8 *Image) {
  STATIC CONST CHAR8 Name[] = "t420-update-id";
  STATIC CONST CHAR8 Id[] = "T420-COREBOOT-UPDATE-V1\n";
  UINTN I;
  for (I = CODE_OFFSET; I + 24 + sizeof(Name) <= BIOS_SIZE; I += 64) {
    CONST UINT8 *H = Image + I;
    UINT32 Length, DataOffset;
    if (CompareMem(H, "LARCHIVE", 8)) continue;
    Length = Be32(H + 8);
    DataOffset = Be32(H + 20);
    if (DataOffset < 24 + sizeof(Name) || DataOffset > BIOS_SIZE - I ||
        Length > BIOS_SIZE - I - DataOffset) continue;
    if (!CompareMem(H + 24, Name, sizeof(Name)) && Length == sizeof(Id) - 1 &&
        !CompareMem(H + DataOffset, Id, sizeof(Id) - 1)) return TRUE;
  }
  return FALSE;
}

/* GOP file picker. All displayed names are sanitized ASCII; paths are kept
 * as native CHAR16 and opened through the current directory handle. */
#include <Protocol/GraphicsOutput.h>

#define TF_W 640
#define TF_H 420
#define TF_MAX 128
#define TF_ROWS 10
typedef struct {
  CHAR16 Name[256];
  BOOLEAN Dir;
  UINTN Volume;
} TF_ENTRY;
STATIC TF_ENTRY mEntries[TF_MAX];
STATIC EFI_HANDLE *mVolumes;
STATIC CHAR16 mSelectedName[256];
STATIC CHAR16 mVolumeLabels[TF_MAX][256];
STATIC UINTN mVolumeCount;
STATIC EFI_GRAPHICS_OUTPUT_PROTOCOL *mGop;
STATIC EFI_GRAPHICS_OUTPUT_BLT_PIXEL *mPanel;

/* A compact 5x7 font, rendered in uppercase for the firmware UI. */
STATIC CONST UINT8 mFont[36][7] = {
 {14,17,17,31,17,17,17},{30,17,17,30,17,17,30},
 {14,17,16,16,16,17,14},{30,17,17,17,17,17,30},
 {31,16,16,30,16,16,31},{31,16,16,30,16,16,16},
 {14,17,16,23,17,17,15},{17,17,17,31,17,17,17},
 {14,4,4,4,4,4,14},{7,2,2,2,18,18,12},
 {17,18,20,24,20,18,17},{16,16,16,16,16,16,31},
 {17,27,21,21,17,17,17},{17,25,21,19,17,17,17},
 {14,17,17,17,17,17,14},{30,17,17,30,16,16,16},
 {14,17,17,17,21,18,13},{30,17,17,30,20,18,17},
 {15,16,16,14,1,1,30},{31,4,4,4,4,4,4},
 {17,17,17,17,17,17,14},{17,17,17,17,17,10,4},
 {17,17,17,21,21,21,10},{17,17,10,4,10,17,17},
 {17,17,10,4,4,4,4},{31,1,2,4,8,16,31},
 {14,17,19,21,25,17,14},{4,12,4,4,4,4,14},
 {14,17,1,2,4,8,31},{30,1,1,14,1,1,30},
 {2,6,10,18,31,2,2},{31,16,16,30,1,1,30},
 {14,16,16,30,17,17,14},{31,1,2,4,8,8,8},
 {14,17,17,14,17,17,14},{14,17,17,15,1,1,14}
};
STATIC EFI_GRAPHICS_OUTPUT_BLT_PIXEL TfColor(UINT8 R, UINT8 G, UINT8 B) {
  EFI_GRAPHICS_OUTPUT_BLT_PIXEL C;
  C.Red=R; C.Green=G; C.Blue=B; C.Reserved=0; return C;
}
STATIC VOID TfRect(UINTN X, UINTN Y, UINTN W, UINTN H,
                   EFI_GRAPHICS_OUTPUT_BLT_PIXEL C) {
  UINTN I,J;
  if (X>=TF_W || Y>=TF_H || W>TF_W-X || H>TF_H-Y) return;
  for (I=Y;I<Y+H;I++) for (J=X;J<X+W;J++) mPanel[I*TF_W+J]=C;
}
STATIC VOID TfText(UINTN X, UINTN Y, CONST CHAR16 *Text, UINTN Max,
                   EFI_GRAPHICS_OUTPUT_BLT_PIXEL C) {
  UINTN N,R,B; CHAR16 Ch; UINT8 Bits;
  for (N=0;N<Max && Text[N] && X+10<=TF_W;N++,X+=12) {
    Ch=Text[N]; if (Ch>=L'a' && Ch<=L'z') Ch-=32;
    for (R=0;R<7;R++) {
      Bits=0;
      if (Ch>=L'A' && Ch<=L'Z') Bits=mFont[Ch-L'A'][R];
      else if (Ch>=L'0' && Ch<=L'9') Bits=mFont[26+Ch-L'0'][R];
      else if (Ch==L'.') Bits=R==6?4:0;
      else if (Ch==L'-') Bits=R==3?14:0;
      else if (Ch==L'_') Bits=R==6?31:0;
      else if (Ch==L'/' || Ch==L'\\') Bits=(UINT8)(1U<<(R<5?R:4));
      else if (Ch==L':') Bits=(R==2 || R==5)?4:0;
      else if (Ch==L'[') Bits=(R==0 || R==6)?14:8;
      else if (Ch==L']') Bits=(R==0 || R==6)?14:2;
      else if (Ch!=L' ') Bits=(R==0 || R==3)?14:((R==1 || R==2 || R==6)?2:0);
      for (B=0;B<5;B++) if (Bits & (1U<<(4-B))) TfRect(X+B*2,Y+R*2,2,2,C);
    }
  }
}
STATIC EFI_STATUS TfBegin(VOID) {
  EFI_STATUS S;
  S=gBS->LocateProtocol(&gEfiGraphicsOutputProtocolGuid,NULL,(VOID **)&mGop);
  if (EFI_ERROR(S) || !mGop->Mode || !mGop->Mode->Info ||
      mGop->Mode->Info->HorizontalResolution<TF_W ||
      mGop->Mode->Info->VerticalResolution<TF_H) return EFI_UNSUPPORTED;
  mPanel=AllocateZeroPool(TF_W*TF_H*sizeof(*mPanel));
  return mPanel?EFI_SUCCESS:EFI_OUT_OF_RESOURCES;
}
STATIC VOID TfFrame(VOID) {
  TfRect(0,0,TF_W,TF_H,TfColor(24,26,29));
  TfRect(0,0,TF_W,3,TfColor(225,45,54));
  TfText(20,18,L"THINKFLASH",20,TfColor(240,240,240));
  TfRect(20,44,600,1,TfColor(75,78,82));
}
STATIC EFI_STATUS TfShow(VOID) {
  UINTN X=(mGop->Mode->Info->HorizontalResolution-TF_W)/2;
  UINTN Y=(mGop->Mode->Info->VerticalResolution-TF_H)/2;
  return mGop->Blt(mGop,mPanel,EfiBltBufferToVideo,0,0,X,Y,TF_W,TF_H,0);
}
STATIC EFI_STATUS TfKey(EFI_INPUT_KEY *Key) {
  UINTN Event; EFI_STATUS S;
  if (!gST->ConIn) return EFI_UNSUPPORTED;
  do {
    S=gBS->WaitForEvent(1,&gST->ConIn->WaitForKey,&Event);
    if (EFI_ERROR(S)) return S;
    S=gST->ConIn->ReadKeyStroke(gST->ConIn,Key);
  } while (S==EFI_NOT_READY);
  return S;
}
STATIC VOID TfCopyName(CHAR16 *Dest, CONST CHAR16 *Src) {
  UINTN I;
  for (I=0;I<255 && Src[I];I++) Dest[I]=Src[I];
  Dest[I]=0;
}
STATIC EFI_STATUS TfList(EFI_FILE_PROTOCOL *Dir, UINTN *Count) {
  UINT8 *Buf; UINTN Size; EFI_STATUS S;
  *Count=0;
  S=Dir->SetPosition(Dir,0); if (EFI_ERROR(S)) return S;
  Buf=AllocatePool(4096); if (!Buf) return EFI_OUT_OF_RESOURCES;
  while (*Count<TF_MAX) {
    EFI_FILE_INFO *Info;
    Size=4096; S=Dir->Read(Dir,&Size,Buf);
    if (EFI_ERROR(S) || !Size) break;
    if (Size < SIZE_OF_EFI_FILE_INFO+sizeof(CHAR16)) continue;
    Info=(EFI_FILE_INFO *)Buf;
    if ((Info->FileName[0]==L'.' && !Info->FileName[1]) ||
        (Info->FileName[0]==L'.' && Info->FileName[1]==L'.' && !Info->FileName[2])) continue;
    if (!(Info->Attribute & EFI_FILE_DIRECTORY)) {
      UINTN N=0;
      while (Info->FileName[N]) N++;
      if (N<4 || Info->FileName[N-4]!=L'.') continue;
      if (!((Info->FileName[N-3]==L'b' || Info->FileName[N-3]==L'B') &&
            (Info->FileName[N-2]==L'i' || Info->FileName[N-2]==L'I') &&
            (Info->FileName[N-1]==L'n' || Info->FileName[N-1]==L'N')) &&
          !((Info->FileName[N-3]==L'r' || Info->FileName[N-3]==L'R') &&
            (Info->FileName[N-2]==L'o' || Info->FileName[N-2]==L'O') &&
            (Info->FileName[N-1]==L'm' || Info->FileName[N-1]==L'M'))) continue;
    }
    TfCopyName(mEntries[*Count].Name,Info->FileName);
    mEntries[*Count].Dir=!!(Info->Attribute & EFI_FILE_DIRECTORY);
    (*Count)++;
  }
  FreePool(Buf); return S;
}
STATIC VOID TfNumber(CHAR16 *Dest, UINTN N) {
  CHAR16 Rev[24]; UINTN I=0,J;
  do { Rev[I++]=(CHAR16)(L'0'+N%10); N/=10; } while (N && I<23);
  for (J=0;J<I;J++) Dest[J]=Rev[I-1-J];
  Dest[I]=0;
}
STATIC VOID TfVolumeName(CHAR16 *Dest, UINTN N) {
  CONST CHAR16 Prefix[]=L"Volume "; UINTN I;
  for (I=0;Prefix[I];I++) Dest[I]=Prefix[I];
  TfNumber(Dest+I,N+1);
}
STATIC VOID TfVolumeLabel(CHAR16 *Dest, UINTN Index) {
  EFI_SIMPLE_FILE_SYSTEM_PROTOCOL *Fs;
  EFI_FILE_PROTOCOL *Root=NULL;
  EFI_FILE_SYSTEM_INFO *Info;
  UINT8 Buf[1024];
  UINTN Size=sizeof(Buf), I=0, J=0;
  EFI_STATUS S;
  TfVolumeName(Dest,Index);
  S=gBS->HandleProtocol(mVolumes[Index],&gEfiSimpleFileSystemProtocolGuid,(VOID **)&Fs);
  if (EFI_ERROR(S) || EFI_ERROR(Fs->OpenVolume(Fs,&Root))) return;
  S=Root->GetInfo(Root,&gEfiFileSystemInfoGuid,&Size,Buf);
  if (!EFI_ERROR(S) && Size>=SIZE_OF_EFI_FILE_SYSTEM_INFO+sizeof(CHAR16)) {
    Info=(EFI_FILE_SYSTEM_INFO *)Buf;
    if (Info->VolumeLabel[0]) {
      while (Dest[I] && I<240) I++;
      Dest[I++]=L':'; Dest[I++]=L' ';
      while (I<255 && J<(Size-SIZE_OF_EFI_FILE_SYSTEM_INFO)/sizeof(CHAR16) && Info->VolumeLabel[J]) {
        Dest[I++]=Info->VolumeLabel[J++];
      }
      Dest[I]=0;
    }
  }
  Root->Close(Root);
}
STATIC EFI_STATUS TfBrowse(VOID) {
  EFI_FILE_PROTOCOL *Stack[32], *File=NULL;
  UINTN Depth=0,Count,Sel=0,Top=0,I;
  EFI_STATUS S;
  EFI_INPUT_KEY Key;
  BOOLEAN Volumes=TRUE;
  ZeroMem(Stack,sizeof(Stack));
  S=TfBegin(); if (EFI_ERROR(S)) return S;
  S=gBS->LocateHandleBuffer(ByProtocol,&gEfiSimpleFileSystemProtocolGuid,
                            NULL,&mVolumeCount,&mVolumes);
  if (EFI_ERROR(S)) goto Done;
  if (mVolumeCount>TF_MAX) { S=EFI_OUT_OF_RESOURCES; goto Done; }
  for (I=0;I<mVolumeCount;I++) TfVolumeLabel(mVolumeLabels[I],I);
  while (TRUE) {
    if (Volumes) {
      Count=mVolumeCount;
      for (I=0;I<Count;I++) {
        TfCopyName(mEntries[I].Name,mVolumeLabels[I]);
        mEntries[I].Dir=TRUE;
        mEntries[I].Volume=I;
      }
    } else {
      S=TfList(Stack[Depth-1],&Count);
      if (EFI_ERROR(S)) goto Done;
    }
    if (Sel>=Count) Sel=Count?Count-1:0;
    if (Sel<Top) Top=Sel;
    if (Sel>=Top+TF_ROWS) Top=Sel-TF_ROWS+1;
    TfFrame();
    TfText(20,54,Volumes?L"Select a volume":L"Select a BIOS image",50,TfColor(205,207,211));
    TfRect(20,76,600,1,TfColor(75,78,82));
    for (I=Top;I<Count && I<Top+TF_ROWS;I++) {
      UINTN Y=82+(I-Top)*27;
      if (I==Sel) {
        TfRect(20,Y,600,25,TfColor(55,58,64));
        TfRect(20,Y,3,25,TfColor(225,45,54));
      }
      TfText(32,Y+5,mEntries[I].Dir?L"[DIR]":L"[BIN]",5,TfColor(225,85,90));
      {
        CHAR16 Display[43];
        UINTN N=0;
        while (N<42 && mEntries[I].Name[N]) { Display[N]=mEntries[I].Name[N]; N++; }
        if (N==42 && mEntries[I].Name[N]) {
          Display[39]=L'.'; Display[40]=L'.'; Display[41]=L'.';
        }
        Display[N]=0;
        TfText(104,Y+5,Display,42,TfColor(235,235,235));
      }
    }
    if (!Count) TfText(32,92,L"No BIN or ROM images",40,TfColor(160,162,165));
    TfRect(20,364,600,1,TfColor(75,78,82));
    TfText(20,380,L"UP/DOWN: Select  ENTER: Open  BACK: Up  ESC: Exit",48,TfColor(170,173,179));
    S=TfShow(); if (EFI_ERROR(S)) goto Done;
    S=TfKey(&Key); if (EFI_ERROR(S)) goto Done;
    if (Key.ScanCode==SCAN_ESC) { S=EFI_ABORTED; goto Done; }
    if (Key.ScanCode==SCAN_UP && Sel) { Sel--; continue; }
    if (Key.ScanCode==SCAN_DOWN && Sel+1<Count) { Sel++; continue; }
    if (Key.UnicodeChar==L'\b') {
      if (!Volumes) {
        Depth--;
        Stack[Depth]->Close(Stack[Depth]);
        Stack[Depth]=NULL;
        if (!Depth) Volumes=TRUE;
        Sel=Top=0;
      }
      continue;
    }
    if (Key.UnicodeChar!=L'\r' || !Count) continue;
    if (Volumes) {
      EFI_SIMPLE_FILE_SYSTEM_PROTOCOL *Fs;
      S=gBS->HandleProtocol(mVolumes[mEntries[Sel].Volume],
                          &gEfiSimpleFileSystemProtocolGuid,(VOID **)&Fs);
      if (EFI_ERROR(S)) goto Done;
      S=Fs->OpenVolume(Fs,&Stack[0]);
      if (EFI_ERROR(S)) goto Done;
      Depth=1; Volumes=FALSE; Sel=Top=0;
    } else if (mEntries[Sel].Dir) {
      if (Depth>=sizeof(Stack)/sizeof(Stack[0])) continue;
      S=Stack[Depth-1]->Open(Stack[Depth-1],&Stack[Depth],mEntries[Sel].Name,
                             EFI_FILE_MODE_READ,0);
      if (EFI_ERROR(S)) goto Done;
      Depth++; Sel=Top=0;
    } else {
      UINTN Size=BIOS_SIZE;
      TfCopyName(mSelectedName,mEntries[Sel].Name);
      S=Stack[Depth-1]->Open(Stack[Depth-1],&File,mEntries[Sel].Name,EFI_FILE_MODE_READ,0);
      if (EFI_ERROR(S)) goto Done;
      {
        UINT8 InfoBuf[1024];
        UINTN InfoSize=sizeof(InfoBuf);
        EFI_FILE_INFO *Info=(EFI_FILE_INFO *)InfoBuf;
        mDetail=L"Cannot inspect selected file"; mDetailValue=0;
        S=File->GetInfo(File,&gEfiFileInfoGuid,&InfoSize,Info);
        if (!EFI_ERROR(S)) {
          mSourceSize=Info->FileSize;
          mDetail=L"Expected 3 MiB BIOS or 8 MiB ROM";
          mDetailValue=mSourceSize;
          if (mSourceSize==0x800000) S=File->SetPosition(File,BIOS_BASE);
          else if (mSourceSize!=BIOS_SIZE) S=EFI_BAD_BUFFER_SIZE;
        }
      }
      if (!EFI_ERROR(S)) {
        mDetail=L"Cannot read selected image"; mDetailValue=mSourceSize;
        S=File->Read(File,&Size,mImage);
      }
      File->Close(File); File=NULL;
      if (!EFI_ERROR(S) && Size!=BIOS_SIZE) S=EFI_BAD_BUFFER_SIZE;
      goto Done;
    }
  }
Done:
  if (File) File->Close(File);
  while (Depth) { Depth--; Stack[Depth]->Close(Stack[Depth]); }
  if (mVolumes) { FreePool(mVolumes); mVolumes=NULL; }
  /* Keep the GOP panel allocated for the confirmation screen. */
  return S;
}
/* Wrap names into three lines, retaining the extension for long names. */
STATIC VOID TfSelectedNameLines(VOID) {
  CHAR16 Line[49];
  UINTN Len=0, Row, I, Start;
  while (Len<255 && mSelectedName[Len]) Len++;
  for (Row=0;Row<3 && Row*48<Len;Row++) {
    Start=Row*48;
    if (Row==2 && Len>144) {
      Line[0]=L'.'; Line[1]=L'.'; Line[2]=L'.';
      Start=Len-45;
      for (I=0;I<45;I++) Line[I+3]=mSelectedName[Start+I];
      Line[48]=0;
    } else {
      for (I=0;I<48 && Start+I<Len;I++) Line[I]=mSelectedName[Start+I];
      Line[I]=0;
    }
    TfText(20,224+Row*19,Line,48,TfColor(240,240,240));
  }
}
STATIC EFI_STATUS TfConfirm(VOID) {
  EFI_INPUT_KEY Key; EFI_STATUS S;
  TfFrame();
  TfText(20,64,L"Confirm firmware update",48,TfColor(240,240,240));
  TfText(20,94,L"Only the COREBOOT region will be written.",48,TfColor(200,202,206));
  TfText(20,119,L"Keep AC power connected during the update.",48,TfColor(200,202,206));
  TfText(20,144,L"An unsigned image can damage the device.",48,TfColor(245,95,100));
  TfText(20,180,L"Selected image:",48,TfColor(200,202,206));
  TfSelectedNameLines();
  TfRect(20,290,600,1,TfColor(75,78,82));
  TfRect(20,310,180,40,TfColor(145,38,44));
  TfText(68,323,L"Y: WRITE",8,TfColor(245,245,245));
  TfRect(216,310,180,40,TfColor(55,58,64));
  TfText(246,323,L"ESC: CANCEL",11,TfColor(245,245,245));
  S=TfShow(); if (EFI_ERROR(S)) return S;
  while (TRUE) {
    S=TfKey(&Key); if (EFI_ERROR(S)) return S;
    if (Key.UnicodeChar==L'y' || Key.UnicodeChar==L'Y') return EFI_SUCCESS;
    if (Key.ScanCode==SCAN_ESC) return EFI_ABORTED;
  }
}

STATIC VOID TfReadProgress(UINT32 Offset, UINTN Size) {
  if (!mPanel || !mGop || !Size) return;
  TfFrame();
  TfText(20,80,L"Reading installed firmware",48,TfColor(245,245,245));
  TfText(20,108,L"Please wait. No writes have started.",48,TfColor(205,207,211));
  TfRect(20,150,600,18,TfColor(55,58,64));
  TfRect(20,150,600*(UINTN)Offset/Size,18,TfColor(225,45,54));
  TfShow();
}
STATIC VOID TfHex(CHAR16 *Dest, UINT64 Value) {
  STATIC CONST CHAR16 Digits[]=L"0123456789ABCDEF";
  UINTN I;
  Dest[0]=L'0'; Dest[1]=L'x';
  for (I=0;I<16;I++) Dest[2+I]=Digits[(Value >> ((15-I)*4)) & 15];
  Dest[18]=0;
}
STATIC VOID TfMessage(CONST CHAR16 *Title, CONST CHAR16 *Detail,
                      EFI_STATUS Status, UINT64 Value, BOOLEAN Fatal) {
  CHAR16 Hex[19], Val[19];
  EFI_INPUT_KEY Key;
  TfHex(Hex,(UINT64)Status); TfHex(Val,Value);
  if (!mPanel && EFI_ERROR(TfBegin())) {
    Print(L"%s\r\n%s\r\nEFI status %s, value %s\r\n",Title,Detail,Hex,Val);
    if (!Fatal) { Print(L"Press a key to return.\r\n"); TfKey(&Key); }
    else { Print(L"Keep power connected. Do not reboot. Recovery required.\r\n");
           while (TRUE) gBS->Stall(1000000); }
    return;
  }
  TfFrame();
  TfText(20,70,Title,48,Fatal?TfColor(245,95,100):TfColor(240,240,240));
  TfText(20,108,Detail,48,TfColor(205,207,211));
  TfText(20,148,L"EFI status",20,TfColor(170,173,179));
  TfText(180,148,Hex,19,TfColor(245,95,100));
  TfText(20,178,L"Detail value",20,TfColor(170,173,179));
  TfText(180,178,Val,19,TfColor(235,235,235));
  if (Fatal) {
    TfText(20,230,L"Keep power connected. Do not reboot.",48,TfColor(245,95,100));
    TfText(20,258,L"External recovery may be required.",48,TfColor(245,95,100));
  } else {
    TfRect(20,300,600,1,TfColor(75,78,82));
    TfText(20,320,L"Press any key to return",48,TfColor(235,235,235));
  }
  if (EFI_ERROR(TfShow())) {
    Print(L"%s\r\n%s\r\nEFI status %s, value %s\r\n",Title,Detail,Hex,Val);
    if (!Fatal) Print(L"Press a key to return.\r\n");
    else Print(L"Keep power connected. Do not reboot. Recovery required.\r\n");
  }
  if (Fatal) { while (TRUE) gBS->Stall(1000000); }
  TfKey(&Key);
}
/* Success is a separate screen; EFI status is reserved for errors. */
STATIC VOID TfSuccess(UINTN ChangedSectors) {
  CHAR16 Number[24];
  EFI_INPUT_KEY Key;
  TfNumber(Number,ChangedSectors);
  TfFrame();
  TfText(20,70,ChangedSectors?L"Update complete":L"Already up to date",48,TfColor(240,240,240));
  if (ChangedSectors) {
    TfText(20,108,L"Firmware written and verified.",48,TfColor(205,207,211));
    TfText(20,144,L"Sectors written",20,TfColor(170,173,179));
    TfText(216,144,Number,20,TfColor(240,240,240));
    TfText(20,184,L"Restart manually when ready.",48,TfColor(205,207,211));
  } else {
    TfText(20,108,L"No sectors were written.",48,TfColor(205,207,211));
    TfText(20,144,L"Installed firmware already matches.",48,TfColor(205,207,211));
  }
  TfRect(20,280,600,1,TfColor(75,78,82));
  TfText(20,310,L"Press any key to return",48,TfColor(235,235,235));
  if (EFI_ERROR(TfShow()))
    Print(ChangedSectors?L"Update complete. %u sectors written and verified.\r\nPress a key.\r\n":
                         L"Already up to date. No sectors written.\r\nPress a key.\r\n",ChangedSectors);
  TfKey(&Key);
}
STATIC EFI_STATUS Preflight(VOID) {
  UINT32 Rcba, Region, Access;
  UINT16 Status, Device;
  UINT8 Control;
  UINTN I;
  Device=PciRead16(LPC(2));
  mDetail=L"Unsupported LPC controller"; mDetailValue=Device;
  if (PciRead16(LPC(0)) != 0x8086 || Device != 0x1c4f)
    return EFI_UNSUPPORTED;
  Rcba=PciRead32(LPC(0xf0));
  mDetail=L"RCBA is unavailable"; mDetailValue=Rcba;
  if (!(Rcba & 1) || (Rcba & 0xffffc000U) == 0) return EFI_UNSUPPORTED;
  mRcba=Rcba & 0xffffc000U;
  Status=MmioRead16(mRcba+HSFS);
  mDetail=L"Unsupported SPI status or erase size"; mDetailValue=Status;
  if (Status == 0xffff || !(Status & 0x4000) || ((Status >> 3) & 3) != 1)
    return EFI_UNSUPPORTED;
  Region=MmioRead32(mRcba+FREG1);
  mDetail=L"Unexpected BIOS region layout"; mDetailValue=Region;
  if ((Region & 0x7fff) != 0x500 || ((Region >> 16) & 0x7fff) != 0x7ff)
    return EFI_UNSUPPORTED;
  Access=MmioRead32(mRcba+FRAP);
  mDetail=L"BIOS region access denied"; mDetailValue=Access;
  if ((Access & 0x202) != 0x202) return EFI_ACCESS_DENIED;
  Control=PciRead8(LPC(0xdc));
  mDetail=L"BIOS control prevents writing"; mDetailValue=Control;
  if ((Control & 0x20) || ((Control & 2) && !(Control & 1)))
    return EFI_ACCESS_DENIED;
  for (I=0;I<5;I++) {
    UINT32 Pr=MmioRead32(mRcba+PR0+I*4);
    UINT32 Base=Pr & 0x7fff, Limit=(Pr >> 16) & 0x7fff;
    mDetail=L"SPI protected range overlaps COREBOOT"; mDetailValue=Pr;
    if ((Pr & 0x80000000U) && Base <= Limit && Base <= 0x7ff && Limit >= 0x591)
      return EFI_ACCESS_DENIED;
  }
  mDetail=L"SPI controller busy"; mDetailValue=Status;
  return WaitReady();
}

STATIC EFI_STATUS SetWrite(BOOLEAN Enable, UINT8 *Original) {
  UINT8 V;
  if (Enable) {
    *Original = PciRead8(LPC(0xdc));
    if ((*Original & 0x20) || ((*Original & 2) && !(*Original & 1)))
      return EFI_ACCESS_DENIED;
    PciWrite8(LPC(0xdc), *Original | 1);
    V = PciRead8(LPC(0xdc));
    if (!(V & 1)) return EFI_ACCESS_DENIED;
    mWriteEnabled = TRUE;
  } else {
    mWriteEnabled = FALSE;
    PciWrite8(LPC(0xdc), *Original);
  }
  return EFI_SUCCESS;
}

STATIC EFI_STATUS WriteCode(VOID) {
  UINT8 Original = 0;
  UINT8 Verify[SECTOR_SIZE];
  UINT32 Offset;
  mDetail=L"Cannot enable BIOS writes";
  mDetailValue=PciRead8(LPC(0xdc));
  EFI_STATUS S = SetWrite(TRUE, &Original);
  if (EFI_ERROR(S)) return S;
  for (Offset = CODE_OFFSET; Offset < BIOS_SIZE; Offset += SECTOR_SIZE) {
    UINT32 J;
    if (!CompareMem(mOld + Offset, mImage + Offset, SECTOR_SIZE)) continue;
    if (((Offset - CODE_OFFSET) & 0x1ffff) == 0) {
      TfFrame();
      TfText(20,80,L"Writing firmware. Do not power off.",50,TfColor(245,245,245));
      TfRect(20,125,600,18,TfColor(55,58,64));
      TfRect(20,125,600*(Offset-CODE_OFFSET)/(BIOS_SIZE-CODE_OFFSET),18,TfColor(225,45,54));
      TfShow();
    }
    mWriteStarted=TRUE;
    mDetail=L"SPI erase or write failed";
    S = Cycle(BIOS_BASE + Offset, 3, NULL, 64);
    if (EFI_ERROR(S)) break;
    for (J = 0; J < SECTOR_SIZE; J += 64) {
      UINTN K;
      for (K = 0; K < 64 && mImage[Offset + J + K] == 0xff; K++) {}
      if (K == 64) continue;
      S = Cycle(BIOS_BASE + Offset + J, 2, mImage + Offset + J, 64);
      if (EFI_ERROR(S)) break;
    }
    if (EFI_ERROR(S)) break;
    mDetail=L"Sector verification failed";
    S = ReadCode(Offset, Verify, sizeof(Verify));
    if (EFI_ERROR(S) || CompareMem(Verify, mImage + Offset, sizeof(Verify))) {
      if (!EFI_ERROR(S)) S = EFI_CRC_ERROR;
      break;
    }
  }
  SetWrite(FALSE, &Original);
  if (EFI_ERROR(S)) return S;
  mDetail=L"Final verification failed";
  /* Verify the entire code area, including sectors skipped above. */
  for (Offset = CODE_OFFSET; Offset < BIOS_SIZE; Offset += SECTOR_SIZE) {
    mDetail=L"Sector verification failed";
    S = ReadCode(Offset, Verify, sizeof(Verify));
    if (EFI_ERROR(S)) return S;
    if (CompareMem(Verify, mImage + Offset, sizeof(Verify))) return EFI_CRC_ERROR;
  }
  return EFI_SUCCESS;
}

EFI_STATUS EFIAPI UefiMain(EFI_HANDLE ImageHandle, EFI_SYSTEM_TABLE *SystemTable) {
  EFI_STATUS S;
  UINTN Offset, ChangedSectors=0;
  (VOID)ImageHandle;
  (VOID)SystemTable;
  mDetail=L"Cannot disable firmware watchdog"; mDetailValue=0;
  S=gBS->SetWatchdogTimer(0,0,0,NULL);
  if (EFI_ERROR(S)) goto Done;
  mDetail=L"Cannot allocate image buffers"; mDetailValue=BIOS_SIZE;
  mImage=AllocatePool(BIOS_SIZE);
  mOld=AllocatePool(BIOS_SIZE);
  if (!mImage || !mOld) { S=EFI_OUT_OF_RESOURCES; goto Done; }
  mDetail=L"Cannot open filesystem or image"; mDetailValue=0;
  S=TfBrowse();
  if (EFI_ERROR(S)) goto Done;
  mDetail=L"Image FMAP layout is incompatible"; mDetailValue=mSourceSize;
  if (!ValidFmap(mImage)) { S=EFI_SECURITY_VIOLATION; goto Done; }
  mDetail=L"Image lacks T420 update marker";
  if (!HasBoardId(mImage)) { S=EFI_SECURITY_VIOLATION; goto Done; }
  S=Preflight();
  if (EFI_ERROR(S)) goto Done;
  mDetail=L"Cannot read installed SPI region";
  mShowReadProgress=TRUE;
  S=ReadCode(FMAP_OFFSET,mOld+FMAP_OFFSET,BIOS_SIZE-FMAP_OFFSET);
  mShowReadProgress=FALSE;
  if (EFI_ERROR(S)) goto Done;
  mDetail=L"Installed FMAP is incompatible"; mDetailValue=0;
  if (!ValidFmap(mOld)) { S=EFI_SECURITY_VIOLATION; goto Done; }
  mDetail=L"Installed BIOS lacks T420 marker";
  if (!HasBoardId(mOld)) { S=EFI_SECURITY_VIOLATION; goto Done; }
  mDetail=L"Installed and new FMAP differ";
  if (CompareMem(mOld+FMAP_OFFSET,mImage+FMAP_OFFSET,SECTOR_SIZE)) {
    S=EFI_SECURITY_VIOLATION; goto Done;
  }
  for (Offset=CODE_OFFSET;Offset<BIOS_SIZE;Offset+=SECTOR_SIZE)
    if (CompareMem(mOld+Offset,mImage+Offset,SECTOR_SIZE)) ChangedSectors++;
  if (!ChangedSectors) {
    TfSuccess(0);
    S=EFI_SUCCESS;
    goto Done;
  }
  S=TfConfirm();
  if (EFI_ERROR(S)) goto Done;
  S=WriteCode();
  if (!EFI_ERROR(S)) TfSuccess(ChangedSectors);
Done:
  if (EFI_ERROR(S) && S!=EFI_ABORTED)
    TfMessage(mWriteStarted?L"Flash failed":L"Update stopped",mDetail,S,mDetailValue,mWriteStarted);
  if (mPanel) { FreePool(mPanel); mPanel=NULL; }
  if (mOld) FreePool(mOld);
  if (mImage) FreePool(mImage);
  return S;
}
