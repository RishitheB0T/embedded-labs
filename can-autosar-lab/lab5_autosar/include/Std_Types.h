/*
 * Std_Types.h - AUTOSAR's basic types, used by every module.
 *
 * Plain idea: C's int can be 16 or 32 bits depending on the chip. AUTOSAR
 * code never guesses: it uses fixed-size names like uint8 and uint16, and one
 * standard return type for "it worked" or "it didn't".
 *
 * Java analogy: Java's byte/short/int are fixed sizes already. In C you get
 * that only through types like these.
 */
#ifndef STD_TYPES_H
#define STD_TYPES_H

#include <stdint.h>

typedef uint8_t  uint8;
typedef uint16_t uint16;
typedef uint32_t uint32;
typedef int8_t   sint8;
typedef int16_t  sint16;
typedef int32_t  sint32;
typedef uint8_t  boolean;

#ifndef TRUE
#define TRUE  1u
#define FALSE 0u
#endif

#define NULL_PTR ((void *)0)       /* AUTOSAR's name for NULL (it lives in Compiler.h there) */

typedef uint8 Std_ReturnType;      /* the return type of almost every AUTOSAR function */
#define E_OK      ((Std_ReturnType)0u)
#define E_NOT_OK  ((Std_ReturnType)1u)

#endif
