"""FOCUS NVFP4 QAT step on a Qwen-sized weight (fake-quant forward, linear, loss, backward), the native-test
packing scenarios, a no-grad pass as in quant_inplace, and small rounding / dtype / gradient cases."""
import hashlib
from types import SimpleNamespace
import torch
import torch.nn.functional as F

TARGET_MODULES = ['angelslim.compressor.qat.modules.quantizer']

def setup():
    global Quantizer, element, pack, unpack
    from angelslim.compressor.qat.modules.quantizer import Quantizer, _quant_fp4_element
    from angelslim.compressor.quant.modules.nvfp4 import nvfp4_quantize_pack, nvfp4_unpack_dequantize
    element, pack, unpack = _quant_fp4_element, nvfp4_quantize_pack, nvfp4_unpack_dequantize
    torch.set_num_threads(1)

def make_inputs(seed, split='dev'):
    gen = torch.Generator().manual_seed(seed + (100000 if split == 'test' else 0))
    cases = []
    info = SimpleNamespace(quant_algo='w4a8_fp8', quant_algo_info={'w':'int4_per-group', 'a':'fp8_per-token-dynamic', 'w_group_size':16})
    for shape, subgroup in [((2048,4096),False), ((3,64),False), ((3,64),True)]:
        weight = torch.randn(shape, generator=gen)
        config = {'weight': {'qtype':'nvfp4', 'granularity':'per-group', 'group_size':16, 'is_sym':True, 'dynamic':False, 'mantissa_rounding':'even', 'use_subgroup_scale':subgroup, 'num_sub':2}}
        quant = Quantizer(config, info, x=weight, weight_shape=shape)
        with torch.no_grad():
            if shape[0] == 3:
                quant.max_scale.copy_(torch.linspace(.625,1.5,12).reshape(3,4))
            if subgroup:
                quant.quant_max_scale.copy_(torch.linspace(-1.5,2.,quant.quant_max_scale.numel()).reshape_as(quant.quant_max_scale))
        cases.append((weight,quant,subgroup))
    # Layer input for the training step on the large weight.
    acts = torch.randn((4,4096), generator=gen)
    # No-grad input, already scaled and clamped as _fake_quant_nvfp4 passes it, with rounding boundaries at seeded places.
    flat = (torch.randn((256,4096), generator=gen) * 2).clamp_(-6., 6.)
    ties = torch.tensor([0., .25, .5, .75, 1., 1.25, 1.5, 1.75, 2., 2.5, 3., 3.5, 4., 5., 6.])
    edges = torch.cat((ties, torch.nextafter(ties, torch.full_like(ties, 7.)), torch.nextafter(ties, torch.full_like(ties, -7.))))
    edges = torch.cat((edges, -edges)).clamp_(-6., 6.).repeat(64)
    flat.view(-1)[torch.randperm(flat.numel(), generator=gen)[:edges.numel()]] = edges
    return cases, acts, flat

def run(inputs):
    cases, acts, flat = inputs
    outputs = []
    for weight, quant, subgroup in cases:
        # Grad on, as in QAT training and the native export tests: max_scale is a Parameter.
        quant.max_scale.grad = None
        result = quant(weight)
        if weight.shape[0] == 3:
            with torch.no_grad():
                args = {'quant_max_scale':quant.quant_max_scale, 'num_sub':2} if subgroup else {}
                packed, local, glob = pack(weight, quant.max_scale, quant.scale_2, **args)
                restored = unpack(packed,local,glob)
            outputs.append((result,packed,local,glob,restored))
        else:
            # The rest of the training step, as QuantLinear.forward and the block trainer do it:
            # linear on the fake-quant weight, loss, backward to the learnable weight scale.
            loss = F.linear(acts, result).square().mean()
            loss.backward()
            outputs.append((result, loss, quant.max_scale.grad))
    # No-grad call, as quant_inplace does once training is over.
    with torch.no_grad():
        outputs.append(element(flat, 2, 3, 6., 'even'))
    # Small semantic cases cover rounding boundaries, dtypes, strides and STE gradients.
    for dtype in (torch.float32,torch.float64,torch.float16,torch.bfloat16):
        for mode in ('even','nearest','floor'):
            for ebits in (0,2):
                ties = torch.tensor([0., .25, .75, 1.25, 1.75, 2.5, 3.5, 5.], dtype=dtype)
                edges = torch.cat((ties, torch.nextafter(ties, torch.full_like(ties, float('inf'))), torch.nextafter(ties, torch.full_like(ties, -float('inf')))))
                x = torch.cat((torch.linspace(-8,8,257,dtype=dtype),edges,-edges)).reshape(1,-1).t().requires_grad_()
                y = element(x,ebits,3,6.,mode)
                grad, = torch.autograd.grad(y.sum(),x)
                with torch.no_grad():
                    plain = element(x.detach(),ebits,3,6.,mode)
                outputs.append((y,grad,x,plain))
    try:
        element(torch.ones(3),2,3,6.,'unsupported')
    except Exception as exc:
        outputs.append((type(exc).__module__,type(exc).__qualname__,str(exc)))
    return outputs

def normalize(out):
    if isinstance(out,torch.Tensor):
        data = out.detach().cpu().contiguous()
        return {'type':str(type(out)), 'dtype':str(out.dtype),'shape':list(out.shape), 'device':str(out.device),'requires_grad':out.requires_grad, 'values_sha256':hashlib.sha256(data.reshape(-1).view(torch.uint8).numpy().tobytes()).hexdigest()}
    if isinstance(out,(tuple,list)):
        return {'type':type(out).__name__, 'items':[normalize(v) for v in out]}
    return out
