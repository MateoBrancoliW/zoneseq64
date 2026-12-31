/* SPDX-License-Identifier: Apache-2.0
 * One pin engine. Every instruction takes 1 clock plus a delay counted in
 * half-clock "ticks" (8.33 ns at 60 MHz). A phase bit carries the odd tick, so
 * output edges land on either clock edge and program time adds up exactly.
 */
`default_nettype none
module engine (
    input  wire        clk, rst_n, run,
    input  wire        in0, in1, sync,
    input  wire [7:0]  flags,
    output reg  [7:0]  flag_set, flag_clr,
    output wire [3:0]  pin_ddr,
    output reg  [3:0]  oe,
    input  wire [3:0]  init_pin, init_oe,
    input  wire [15:0] p0, p1,
    input  wire [5:0]  wrap_top, wrap_bot,
    output wire [5:0]  pc_o,
    // photon and zone unit
    output wire [3:0]  zop, output wire zop_v, output wire [5:0] zval,
    input  wire [7:0]  wcount, trim,
    input  wire [15:0] ir,
    input  wire [7:0]  tx_data,
    input  wire        tx_ne, rx_full,
    output reg         tx_pop,
    output wire [7:0]  rx_data,
    output reg         rx_push,
    output wire        halted_o
);
  localparam JMP=0, WAIT=1, OUT=2, IN=3, SET=4, DIR=5, LD=6, MISC=7;
  reg [5:0]  pc;
  reg [15:0] x, y, dcnt, cnt;
  reg [7:0]  osr, isr;
  reg [3:0]  obits, ibits, pin;
  reg        phase, halted, cnt_en, in0_d;

  wire [2:0] op  = ir[15:13];
  // JMP borrows the top delay bit as address bit 5, so its delay is 0-15 ticks
  wire [4:0] dly = (op==JMP) ? {1'b0,ir[11:8]} : ir[12:8];
  wire [7:0] imm = ir[7:0];
  wire [3:0] fn  = imm[7:4];
  assign pc_o = pc;
  assign rx_data = isr;
  assign halted_o = halted;

  assign zop = imm[3:0];
  assign zop_v = go && op==MISC && fn==4'd13;
  assign zval = x[5:0];

  // ---- decode ------------------------------------------------------------
  wire wsrc = (imm[6:5]==2'd0) ? in0 : (imm[6:5]==2'd1) ? in1 :
              (imm[6:5]==2'd2) ? flags[imm[2:0]] : sync;
  wire wait_ok   = (wsrc == imm[7]);
  wire is_pull   = (op==MISC) && (fn==4'd0);
  wire stall     = (op==WAIT && !wait_ok) || (is_pull && !tx_ne) ||
                   (op==MISC && fn==4'd1 && imm[0] && rx_full);  // PUSHB blocks
  wire go        = run && !halted && (dcnt==0) && !stall;
  wire is_dlyx   = (op==MISC) && (fn==4'd2);
  wire is_dlyy   = (op==MISC) && (fn==4'd3);
  wire [15:0] ticks = (op==LD) ? 16'd0 : is_dlyx ? x : is_dlyy ? y : {11'd0,dly};
  wire        ph_in = (op==WAIT) ? 1'b0 : phase;   // a WAIT re-aligns to the clock
  wire [16:0] tsum  = {1'b0,ticks} + {16'd0,ph_in};

  reg cond;
  always @* case (imm[7:5])
    3'd0: cond = 1'b1;
    3'd1: cond = (x!=0);
    3'd2: cond = (y!=0);
    3'd3: cond = in0;
    3'd4: cond = in1;
    3'd5: cond = (obits!=0);
    3'd6: cond = (ibits!=4'd8);
    default: cond = tx_ne;
  endcase

  wire obit = imm[2] ? osr[7] : osr[0];
  wire ibit = imm[0] ? in1 : in0;
  reg [3:0] pin_n;
  always @* begin
    pin_n = pin;
    if (go) case (op)
      OUT: begin
        if (imm[4]) pin_n[imm[7:6]] = imm[5];
        pin_n[imm[1:0]] = obit ^ imm[3];
      end
      IN:  if (imm[4]) pin_n[imm[7:6]] = imm[5];
      SET: pin_n = (pin & ~imm[7:4]) | (imm[3:0] & imm[7:4]);
      default: ;
    endcase
  end

  always @* begin
    tx_pop   = go && is_pull;
    rx_push  = go && (op==MISC) && (fn==4'd1);
    flag_set = (go && op==MISC && fn==4'd4) ? (8'd1 << imm[2:0]) : 8'd0;
    flag_clr = (go && op==WAIT && imm[6:5]==2'd2 && imm[7]) ? (8'd1 << imm[2:0]) : 8'd0;
  end

  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      pc<=0; x<=0; y<=0; dcnt<=0; cnt<=0; osr<=0; isr<=0; obits<=0; ibits<=0;
      pin<=0; oe<=0; phase<=0; halted<=0; cnt_en<=0; in0_d<=0;
    end else begin
      in0_d <= in0;
      if (!run) begin
        pc<=0; dcnt<=0; obits<=0; ibits<=0; phase<=0; halted<=0; cnt_en<=0; x<=0; y<=0;
        pin<=init_pin; oe<=init_oe;
      end else begin
        if (cnt_en && in0 && !in0_d) cnt <= cnt + 16'd1;
        if (dcnt!=0) dcnt <= dcnt - 16'd1;
        if (go) begin
          pin   <= pin_n;
          dcnt  <= tsum[16:1];
          phase <= tsum[0];
          pc    <= (pc==wrap_top) ? wrap_bot : pc + 6'd1;
          case (op)
            JMP: begin
              if (cond) pc <= {ir[12],imm[4:0]};
              if (imm[7:5]==3'd1 && x!=0) x <= x - 16'd1;
              if (imm[7:5]==3'd2 && y!=0) y <= y - 16'd1;
            end
            OUT: if (!imm[3]) begin
              osr <= imm[2] ? {osr[6:0],1'b0} : {1'b0,osr[7:1]};
              if (obits!=0) obits <= obits - 4'd1;
            end
            IN: begin
              isr <= imm[2] ? {isr[6:0],ibit} : {ibit,isr[7:1]};
              if (ibits!=4'd8) ibits <= ibits + 4'd1;
            end
            DIR: oe <= (oe & ~imm[7:4]) | (imm[3:0] & imm[7:4]);
            LD: case (ir[12:11])
              2'd0: x <= {8'd0,imm};
              2'd1: x[15:8] <= imm;
              2'd2: y <= {8'd0,imm};
              2'd3: y[15:8] <= imm;
            endcase
            MISC: case (fn)
              4'd0:  begin osr <= tx_data; obits <= 4'd8; end
              4'd1:  ibits <= 0;
              4'd5:  if (imm[0]) y <= p0; else x <= p0;
              4'd6:  if (imm[0]) y <= y + p1; else x <= x + p1;
              4'd7:  halted <= 1'b1;
              4'd8:  begin cnt <= 0; cnt_en <= 1'b1; end
              4'd9:  cnt_en <= 1'b0;
              4'd10: isr <= imm[0] ? cnt[15:8] : cnt[7:0];
              4'd11: begin osr <= isr; obits <= 4'd8; end
              4'd12: ibits <= 0;
              4'd13: case (imm[3:0])
                4'd9:  x <= x + {{8{trim[7]}},trim};
                4'd10: x <= {8'd0,wcount};
                4'd11: x <= ({8'd0,wcount} > y) ? {8'd0,wcount} - y : 16'd0;
                default: ;
              endcase
              default: ;
            endcase
            default: ;
          endcase
        end
      end
    end

  // ---- double-data-rate output -------------------------------------------
  // First half of the next clock shows the old value when phase=1, the second
  // half always shows the new one. out = p ^ n: only one flop toggles per edge,
  // so the pad never glitches.
  reg [3:0] p, n;
  wire [3:0] first = phase ? pin : pin_n;
  always @(posedge clk or negedge rst_n) if (!rst_n) p <= 0; else p <= first ^ n;
  always @(negedge clk or negedge rst_n) if (!rst_n) n <= 0; else n <= pin ^ p;
  assign pin_ddr = p ^ n;
endmodule
