/* SPDX-License-Identifier: Apache-2.0
 * Photon capture and 64-zone unit. Capture and tag scheme from zone-pulse-asic.
 *
 * Engine ops: 0 gate off, 1 gate on (latches the zone for counting), 2 zone+1,
 * 3 load one-hot select for the zone, 4-7 load host pattern 0-3, 8 zone=0,
 * 9 X+=trim[zone], 10 X=window count, 11 X=max(count-Y,0), 12 zone=X.
 *
 * A load shifts 64 select bits out on four data lines in 48 clocks (0.8 us at
 * 60 MHz), in the background. The board latches them on an ordinary engine pin, so the swap of
 * all 64 zones lands on an 8.33 ns edge.
 */
`default_nettype none
module photon (
    input  wire        clk, clk_n, rst_n,
    input  wire [1:0]  spad,
    input  wire [15:0] zop, input wire [3:0] zop_v, input wire [23:0] zval,
    output reg  [7:0]  wcount,
    output wire [7:0]  trim,
    output wire [7:0]  special,       // {0,0,busy,d3,d2,d1,d0,sck}
    input  wire        clr, wr_pat, wr_trim, rd_first, tagsp,
    input  wire [7:0]  addr, din,
    output reg  [7:0]  rd
);
  // ---- engine ops (one-hot OR across engines) ----
  reg [15:0] o; reg [5:0] zs; integer i;
  always @* begin
    o = 0; zs = 0;
    for (i=0;i<4;i=i+1) if (zop_v[i]) begin o[zop[4*i+:4]] = 1'b1; zs = zval[6*i+:6]; end
  end

  // ---- asynchronous capture: each photon toggles a flop, sampled on both edges ----
  reg ta, tb;
  always @(posedge spad[0] or negedge rst_n) if (!rst_n) ta <= 0; else ta <= ~ta;
  always @(posedge spad[1] or negedge rst_n) if (!rst_n) tb <= 0; else tb <= ~tb;
  reg [1:0] p0,p1,p2,n0,n1,n2,n3;
  always @(posedge clk_n or negedge rst_n) if (!rst_n) n0 <= 0; else n0 <= {tb,ta};
  always @(posedge clk or negedge rst_n)
    if (!rst_n) {p0,p1,p2,n1,n2,n3} <= 0;
    else begin p0<={tb,ta}; p1<=p0; p2<=p1; n1<=n0; n2<=n1; n3<=n2; end

  reg gate,g1,g2,g3; reg [9:0] tcnt; reg [5:0] z, gz;
  wire [1:0] h1 = (p2^n3) & {2{g3}}, h2 = (n2^p2) & {2{g2}};
  wire [2:0] hits = {2'd0,h1[0]}+{2'd0,h1[1]}+{2'd0,h2[0]}+{2'd0,h2[1]};
  wire [10:0] t2 = {tcnt,1'b0};
  wire [10:0] tagA = h1[0] ? t2-11'd1 : t2, tagB = h1[1] ? t2-11'd1 : t2;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin gate<=0;g1<=0;g2<=0;g3<=0;tcnt<=0;z<=0;gz<=0;wcount<=0; end
    else begin
      g1<=gate; g2<=g1; g3<=g2;
      tcnt <= !g2 ? 10'd0 : (&tcnt ? tcnt : tcnt+10'd1);
      if (clr) begin gate<=0; z<=0; wcount<=0; end
      else begin
        if (o[1]) begin gate<=1; gz<=z; wcount<=0; end
        else begin
          if (o[0]) gate<=0;
          if (hits!=0) wcount <= (wcount>8'd251) ? 8'd255 : wcount+{5'd0,hits};
        end
        if (o[8]) z<=0; else if (o[12]) z<=zs; else if (o[2]) z<=z+6'd1;
      end
    end

  // ---- 64 totals; a valid bit per zone makes clearing instant ----
  reg [15:0] cnt [0:63]; reg [63:0] val;
  wire [15:0] cur = val[gz] ? cnt[gz] : 16'd0;
  integer jc, jt, jp;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) for (jc=0;jc<64;jc=jc+1) cnt[jc] <= 16'd0;
    else if (hits!=0) cnt[gz] <= cur + {13'd0,hits};
  always @(posedge clk or negedge rst_n)
    if (!rst_n) val<=0; else if (clr) val<=0; else if (hits!=0) val[gz]<=1'b1;

  // ---- time tags ----
  wire [16:0] fa, fb; wire na, nb, oa, ob;
  tagfifo qa (.clk(clk),.rst_n(rst_n),.clr(clr),.push(h1[0]|h2[0]),.din({gz,tagA}),
    .pop(rd_first && addr[3:0]==4'd2),.dout(fa),.ne(na),.ovf(oa));
  tagfifo qb (.clk(clk),.rst_n(rst_n),.clr(clr),.push(h1[1]|h2[1]),.din({gz,tagB}),
    .pop(rd_first && addr[3:0]==4'd6),.dout(fb),.ne(nb),.ovf(ob));

  // ---- per-zone timing trim, signed ticks ----
  reg [7:0] tm [0:63];
  always @(posedge clk or negedge rst_n)
    if (!rst_n) for (jt=0;jt<64;jt=jt+1) tm[jt] <= 8'd0;
    else if (wr_trim) tm[addr[5:0]] <= din;
  assign trim = tm[z];

  // ---- zone select loader: 4 lanes of 16 bits ----
  reg [7:0] pat [0:31];
  always @(posedge clk or negedge rst_n)
    if (!rst_n) for (jp=0;jp<32;jp=jp+1) pat[jp] <= 8'd0;
    else if (wr_pat) pat[addr[4:0]] <= din;
  reg busy, hot, sck; reg [1:0] ps; reg [3:0] k; reg [5:0] zl; reg [3:0] d; reg d_ok;
  wire start = o[3] | (|o[7:4]);
  wire [3:0] nb4;
  genvar g;
  generate for (g=0; g<4; g=g+1) begin : lane
    wire [1:0] L = g;
    wire [7:0] b = pat[{ps,L,k[3]}];
    assign nb4[g] = hot ? (zl=={L,k}) : b[k[2:0]];
  end endgenerate
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin busy<=0; hot<=0; sck<=0; ps<=0; k<=0; zl<=0; d<=0; end
    else if (start && !busy) begin
      busy<=1; hot<=o[3]; ps<={o[7]|o[6],o[7]|o[5]}; zl<=z; k<=4'd15; sck<=0;
    end else if (busy) begin
      if (!sck) begin if (d_ok) sck<=1; end
      else begin sck<=0; if (k==0) busy<=0; else k<=k-4'd1; end
      d <= nb4;
    end
  // data is registered one clock after k changes; hold sck low for that clock
  always @(posedge clk or negedge rst_n)
    if (!rst_n) d_ok<=0; else d_ok <= busy && !sck && !d_ok;
  assign special = {2'b00,busy,d,sck};

  // ---- host reads ----
  // zone totals are read in two clocks: first one of 16 zones in each quarter, then the quarter.
  // In one clock this was the slowest path on the chip (it crosses the whole layout).
  reg [7:0] zq [0:3]; integer jz;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) for (jz=0; jz<4; jz=jz+1) zq[jz] <= 8'd0;
    else for (jz=0; jz<4; jz=jz+1)
      zq[jz] <= !val[{jz[1:0],addr[4:1]}] ? 8'd0 : addr[0] ? cnt[{jz[1:0],addr[4:1]}][15:8] : cnt[{jz[1:0],addr[4:1]}][7:0];
  always @* begin
    if (!tagsp) rd = zq[addr[6:5]];
    else case (addr[3:0])
      4'd0: rd = {na,1'b0,fa[16:11]}; 4'd1: rd = {5'd0,fa[10:8]}; 4'd2: rd = fa[7:0];
      4'd4: rd = {nb,1'b0,fb[16:11]}; 4'd5: rd = {5'd0,fb[10:8]}; 4'd6: rd = fb[7:0];
      4'd8: rd = {5'd0,busy,ob,oa};
      default: rd = 8'd0;
    endcase
  end
endmodule

module tagfifo (
    input  wire clk, rst_n, clr, push, pop, input wire [16:0] din,
    output wire [16:0] dout, output wire ne, output reg ovf
);
  reg [16:0] m [0:7]; reg [3:0] w, r;
  assign ne = w!=r; assign dout = ne ? m[r[2:0]] : 17'd0;
  wire full = (w-r)==4'd8;
  integer jq;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) for (jq=0;jq<8;jq=jq+1) m[jq] <= 17'd0;
    else if (push && !full) m[w[2:0]] <= din;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin w<=0; r<=0; ovf<=0; end
    else if (clr) begin w<=0; r<=0; ovf<=0; end
    else begin
      if (push && !full) w<=w+4'd1;
      if (pop && ne) r<=r+4'd1;
      if (push && full) ovf<=1;
    end
endmodule
