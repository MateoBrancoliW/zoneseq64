/* SPDX-License-Identifier: Apache-2.0
 * Four pin engines, SPI host port, pad crossbar.
 * SPI (mode 0, MSB first): byte0 = {write, space[2:0], 2'b0, engine[1:0]},
 * byte1 = address, then data with auto-increment.
 */
`default_nettype none
module tt_um_mateobrancoliw_zoneseq64 (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input  wire       ena, clk, rst_n
);
  // One hand-placed inverter makes the falling-edge clock (see clk_inv below).
  wire clk_n;
  clk_inv ckinv (.a(clk), .y(clk_n));

  localparam AW = 5;   // program address bits: 6 = 64 instructions, 5 = 32 (saves about 17% of the slot)
  // ---- input synchronisers ----
  reg [15:0] s1, s2;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin s1<=16'h0002; s2<=16'h0002; end
    else begin s1 <= {uio_in,ui_in}; s2 <= s1; end
  wire sck=s2[0], csn=s2[1], mosi=s2[2], sync=s2[7];

  // ---- SPI slave ----
  reg sck_d; reg [2:0] bitn; reg [1:0] stage; reg [7:0] sh, cmd, addr, so;
  wire rise = sck & ~sck_d & ~csn, fall = ~sck & sck_d & ~csn;
  wire [7:0] rxb = {sh[6:0],mosi};
  wire byte_done = rise && bitn==3'd7;
  wire wr = byte_done && stage==2'd2 && cmd[7];
  wire [2:0] sp = cmd[6:4]; wire [1:0] es = cmd[1:0];
  wire rd_first = rise && bitn==0 && stage==2'd2 && !cmd[7];
  reg load, load2; reg [7:0] rdata;   // load2: one clock later, when the zone totals are ready
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin sck_d<=0; bitn<=0; stage<=0; sh<=0; cmd<=0; addr<=0; so<=0; load<=0; load2<=0; end
    else begin
      sck_d <= sck; load <= 0; load2 <= load;
      if (csn) begin bitn<=0; stage<=0; so<=0; end
      else begin
        if (rise) begin sh<=rxb; bitn<=bitn+3'd1; end
        if (byte_done) case (stage)
          2'd0: begin cmd<=rxb; stage<=2'd1; end
          2'd1: begin addr<=rxb; stage<=2'd2; load<=1; end
          default: begin addr<=addr+8'd1; load<=1; end
        endcase
        if (load2) so <= rdata;
        else if (fall && bitn!=0) so <= {so[6:0],1'b0};
      end
    end

  // ---- registers ----
  reg [3:0] run; reg [7:0] pad [0:15]; reg [7:0] flags;
  integer i;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin run<=0; for (i=0;i<16;i=i+1) pad[i]<=0; end
    else if (wr && sp==3'd3) begin
      if (addr[4]) begin if (!addr[0]) run <= rxb[3:0]; end else pad[addr[3:0]] <= rxb;
    end

  wire [3:0] pa [0:3]; wire [3:0] pb [0:3]; wire [3:0] eo [0:3];
  wire [31:0] fset, fclr; wire [7:0] rx_h [0:3]; wire [7:0] st [0:3];
  wire [7:0] fs = fset[7:0]|fset[15:8]|fset[23:16]|fset[31:24];
  wire [7:0] fc = fclr[7:0]|fclr[15:8]|fclr[23:16]|fclr[31:24];
  always @(posedge clk or negedge rst_n)
    if (!rst_n) flags<=0; else if (run==0) flags<=0; else flags <= (flags & ~fc) | fs;

  // ---- photon and zone unit ----
  wire [15:0] zop; wire [3:0] zop_v; wire [23:0] zval; wire [7:0] wcount, trim, ph_rd;
  wire [7:0] special;
  photon ph (.clk(clk),.clk_n(clk_n),.rst_n(rst_n),.spad(ui_in[6:5]),.zop(zop),.zop_v(zop_v),.zval(zval),
    .wcount(wcount),.trim(trim),.special(special),
    .clr(wr && sp==3'd3 && addr[4] && addr[0]),.wr_pat(wr && sp==3'd6),.wr_trim(wr && sp==3'd7),
    .rd_first(rd_first && sp==3'd5),.tagsp(sp==3'd5),.addr(addr),.din(rxb),.rd(ph_rd));

  genvar g;
  generate for (g=0; g<4; g=g+1) begin : e
    reg [15:0] imem [0:(1<<AW)-1];
    reg [15:0] p0,p1; reg [7:0] insel, init; reg [5:0] wt, wb;
    wire sel = wr && es==g;
    // Every flop has a reset: the library has no plain flop, so a memory bit without
    // one costs an extra tie cell, about 4% of the slot in all.
    integer jm, jf;   // one per block: a shared loop variable counts as two drivers
    always @(posedge clk or negedge rst_n)
    if (!rst_n) for (jm=0;jm<(1<<AW);jm=jm+1) imem[jm] <= 16'd0;
    else if (sel && sp==3'd0) begin
      if (addr[0]) imem[addr[AW:1]][15:8] <= rxb; else imem[addr[AW:1]][7:0] <= rxb;
    end
    always @(posedge clk or negedge rst_n)
      if (!rst_n) begin p0<=0;p1<=0;insel<=0;init<=0;wt<=6'd63;wb<=0; end
      else if (sel && sp==3'd2) case (addr[2:0])
        0: p0[7:0]<=rxb; 1: p0[15:8]<=rxb; 2: p1[7:0]<=rxb; 3: p1[15:8]<=rxb;
        4: insel<=rxb; 5: init<=rxb; 6: wt<=rxb[5:0]; 7: wb<=rxb[5:0];
      endcase
    // FIFOs, 4 deep each way
    reg [7:0] tf [0:3], rf [0:3]; reg [2:0] tw,tr,rw_,rr; reg ovf;
    wire tx_ne = tw!=tr, tx_full = (tw-tr)==3'd4, rx_ne = rw_!=rr, rx_full = (rw_-rr)==3'd4;
    wire tx_pop, rx_push, hlt; wire [7:0] rxd;
    wire twr = sel && sp==3'd1 && !tx_full;
    wire rpop = rd_first && sp==3'd1 && es==g && rx_ne;
    always @(posedge clk or negedge rst_n)
    if (!rst_n) for (jf=0;jf<4;jf=jf+1) begin tf[jf] <= 8'd0; rf[jf] <= 8'd0; end
    else begin
      if (twr) tf[tw[1:0]] <= rxb;
      if (rx_push && !rx_full) rf[rw_[1:0]] <= rxd;
    end
    always @(posedge clk or negedge rst_n)
      if (!rst_n) begin tw<=0;tr<=0;rw_<=0;rr<=0;ovf<=0; end
      else begin
        if (twr) tw<=tw+3'd1;
        if (tx_pop) tr<=tr+3'd1;
        if (rx_push && !rx_full) rw_<=rw_+3'd1;
        if (rpop) rr<=rr+3'd1;
        if (!run[g]) ovf<=0; else if (rx_push && rx_full) ovf<=1;
      end
    assign rx_h[g] = rx_ne ? rf[rr[1:0]] : 8'd0;
    assign st[g] = {2'b0, ovf, hlt, rx_full, rx_ne, tx_full, tx_ne};
    wire [5:0] pc;
    engine u (.clk(clk),.rst_n(rst_n),.run(run[g]),.in0(s2[insel[3:0]]),.in1(s2[insel[7:4]]),
      .sync(sync),.flags(flags),.flag_set(fset[8*g+:8]),.flag_clr(fclr[8*g+:8]),
      .pin_a(pa[g]),.pin_b(pb[g]),.oe(eo[g]),.init_pin(init[3:0]),.init_oe(init[7:4]),.p0(p0),.p1(p1),
      .wrap_top(wt),.wrap_bot(wb),.pc_o(pc),.ir(imem[pc[AW-1:0]]),.tx_data(tf[tr[1:0]]),.tx_ne(tx_ne),.rx_full(rx_full),
      .tx_pop(tx_pop),.rx_data(rxd),.rx_push(rx_push),.halted_o(hlt),.zop(zop[4*g+:4]),.zop_v(zop_v[g]),.zval(zval[6*g+:6]),
      .wcount(wcount),.trim(trim));
  end endgenerate

  always @* case (sp)
    3'd1: rdata = rx_h[es];
    3'd2: rdata = st[es];
    3'd3: rdata = addr[4] ? {4'd0,run} : flags;
    3'd4, 3'd5: rdata = ph_rd;
    default: rdata = 8'h5A;          // ID byte
  endcase

  // ---- pad crossbar: cfg = {special, invert, open_drain, enable, engine[1:0], pin[1:0]} ----
  // The crossbar sits before the pad flops, so only one XOR separates the last
  // flop from the pad. That leaves the falling-edge path enough time, and costs
  // one clock of latency that is the same for every pin.
  wire [15:0] v, o;
  generate for (g=0; g<16; g=g+1) begin : pads
    wire [7:0] cf = pad[g];
    wire en = cf[4], od = cf[5], iv = cf[6], sx = cf[7];
    wire ra = (sx ? special[cf[2:0]] : pa[cf[3:2]][cf[1:0]]) ^ iv;
    wire rb = (sx ? special[cf[2:0]] : pb[cf[3:2]][cf[1:0]]) ^ iv;
    if (g==0) begin : none
      assign v[g] = 1'b0; assign o[g] = 1'b0;
    end else begin : used
      ddr_out uv (.clk(clk),.clk_n(clk_n),.rst_n(rst_n),.a(en & ~od & ra),.b(en & ~od & rb),.q(v[g]));
      if (g<8) begin : fixed
        assign o[g] = 1'b0;
      end else begin : bidir
        wire dr = sx | eo[cf[3:2]][cf[1:0]];
        ddr_out uo (.clk(clk),.clk_n(clk_n),.rst_n(rst_n),.a(en & (od ? ~ra : dr)),.b(en & (od ? ~rb : dr)),.q(o[g]));
      end
    end
  end endgenerate
  assign uo_out  = {v[7:1], so[7]};   // uo[0] is SPI MISO
  assign uio_out = v[15:8];
  assign uio_oe  = o[15:8];
  wire _unused = &{ena, o[7:0], v[0], cmd[3:2], 1'b0};
endmodule

/* Both-edge output. a is shown in the first half of the clock, b in the second.
 * q = p ^ n and only one of the two flops changes per edge, so q never glitches. */
module ddr_out (input wire clk, clk_n, rst_n, a, b, output wire q);
  reg p, n, bq;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin p <= 0; bq <= 0; end else begin p <= a ^ n; bq <= b; end
  always @(posedge clk_n or negedge rst_n) if (!rst_n) n <= 0; else n <= bq ^ p;
  assign q = p ^ n;
endmodule

/* Clock inverter for the falling-edge flops. Written as plain logic, synthesis
 * hung a chain of weak buffers on it: 1.4 ns of extra clock delay in the slow
 * corner, which failed timing and would have shifted every half-clock edge. */
module clk_inv (input wire a, output wire y);
`ifdef __librelane__
  (* keep *) sg13cmos5l_inv_4 u (.A(a), .Y(y));
`else
  assign y = ~a;
`endif
endmodule
