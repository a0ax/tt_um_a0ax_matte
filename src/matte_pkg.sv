// SPDX-License-Identifier: Apache-2.0
// Canonical 208-bit rule record field positions (spec section 17). LSB of each field.
package matte_pkg;
  localparam REC_W = 208;
  localparam P_SVAL = 203, P_SMASK = 198, P_EVAL = 162, P_EMASK = 126;
  localparam P_LVAL = 111, P_LMASK = 96, P_PRIO = 92, P_NEXT = 87, P_UPD = 86;
  localparam P_UO_MASK = 78, P_UO_VAL = 70, P_UIO_MASK = 62, P_UIO_VAL = 54, P_UIO_OE = 46;
  localparam P_T0 = 44, P_T1 = 42, P_TXOP = 39, P_TXRT = 38, P_TXSEL = 34;
  localparam P_RXOP = 31, P_RXSEL = 27, P_CNTOP = 24, P_CNTIMM = 16, P_FSET = 8;
  localparam P_TRC = 6, P_OVR = 5, P_ONESHOT = 4;
endpackage
